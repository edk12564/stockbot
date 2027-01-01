"""Tests for the 10-K step: the 10-K download and the load into the vector database."""
import json

import chromadb
import pytest
import requests
from chromadb.config import Settings

import download_10k

USER_AGENT = "test-agent test@example.com"
SCREEN_HEADER = "cik,ticker,operating_cash_flow_last_10years\n"

ACCESSION_LINK = "/Archives/edgar/data/1/000000000125000001/0000000001-25-000001-index.htm"
NO_ACCESSION_LINK = "/Archives/edgar/data/1/filing-index.htm"
FILING_TEXT = (
    "<DOCUMENT><TYPE>10-K</TYPE><TEXT>page one"
    '<hr style="page-break-after:always"/>page two</TEXT></DOCUMENT>'
)


def search_page(link):
    """Builds an SEC search page with one 10-K row."""
    return (
        '<table class="tableFile2"><tr><th>Filings</th><th>Format</th></tr>'
        f'<tr><td>10-K</td><td><a href="{link}">Documents</a></td></tr></table>'
    )


class FakeResponse:
    """A reply from the SEC site."""

    def __init__(self, text, status_code=200):
        """Sets the body and the status of the reply."""
        self.text = text
        self.status_code = status_code

    def raise_for_status(self):
        """Raises an error for a failed status."""
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} error")


class FakeSec:
    """An SEC site that answers the three requests for one filing."""

    def __init__(self, link=ACCESSION_LINK, status_code=200, search=None, filing=FILING_TEXT):
        """Sets the replies and starts an empty request log."""
        self.link = link
        self.status_code = status_code
        self.search = search
        self.filing = filing
        self.requests = []
        self.kwargs = []

    def get(self, url, headers=None, **kwargs):
        """Records the request and gives the reply for its address."""
        self.requests.append((url, headers or {}))
        self.kwargs.append(kwargs)
        if self.status_code != 200:
            return FakeResponse("", self.status_code)
        if "browse-edgar" in url:
            return FakeResponse(self.search or search_page(self.link))
        if url.endswith("index.htm"):
            return FakeResponse('<a href="/Archives/edgar/data/1/full.txt">Complete submission</a>')
        return FakeResponse(self.filing)


class FakeCollection:
    """A vector database collection that records each change."""

    def __init__(self, fail_for=()):
        """Sets the tickers that fail and starts empty records."""
        self.added = []
        self.deleted = []
        self.fail_for = fail_for

    def add(self, ids, documents, metadatas):
        """Records the documents, or fails for a chosen ticker."""
        if metadatas[0]["ticker"] in self.fail_for:
            raise ValueError("chroma rejects this batch")
        self.added.append({"ids": ids, "documents": documents, "metadatas": metadatas})

    def delete(self, ids=None, where=None):
        """Records the filter of the delete request."""
        self.deleted.append(where)


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """An empty work directory with the SEC contact set."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SEC_USER_AGENT", USER_AGENT)
    return tmp_path


@pytest.fixture
def sleeps(monkeypatch):
    """Replaces the wait and gives the list of recorded waits."""
    calls = []
    monkeypatch.setattr(download_10k.time, "sleep", calls.append)
    return calls


@pytest.fixture
def collection(monkeypatch):
    """Puts a fake collection in place of the vector database."""
    fake = FakeCollection()

    class FakeChroma:
        """A vector database client that gives the fake collection."""

        def __init__(self, path=None):
            """Accepts the path and does nothing."""
            pass

        def get_or_create_collection(self, name):
            """Gives the fake collection."""
            return fake

    monkeypatch.setattr(download_10k.chromadb, "PersistentClient", FakeChroma)
    return fake


def use_sec(monkeypatch, sec):
    """Sends the requests of the step to the fake SEC site."""
    monkeypatch.setattr(download_10k.requests, "get", sec.get)
    return sec


def write_screen_results(workdir, rows=""):
    """Writes a screener result file with the given rows."""
    (workdir / "sec_data").mkdir(exist_ok=True)
    (workdir / "sec_data" / "screen_results.csv").write_text(SCREEN_HEADER + rows)


def test_every_sec_request_sends_the_configured_user_agent(workdir, sleeps, monkeypatch):
    sec = use_sec(monkeypatch, FakeSec())

    download_10k.get_10k_filing_for_cik(1)

    assert len(sec.requests) == 3
    assert [headers["User-Agent"] for url, headers in sec.requests] == [USER_AGENT] * 3
    assert sleeps, "the script must keep the sleep call after a download"


def test_missing_user_agent_stops_the_run(workdir, sleeps, monkeypatch):
    sec = use_sec(monkeypatch, FakeSec())
    monkeypatch.setenv("SEC_USER_AGENT", "")

    with pytest.raises(SystemExit) as exit_info:
        download_10k.get_10k_filing_for_cik(1)

    assert exit_info.value.code not in (0, None)
    assert sec.requests == []


def test_fallback_download_writes_raw_file_to_10k_directory(workdir, sleeps, monkeypatch):
    use_sec(monkeypatch, FakeSec(link=NO_ACCESSION_LINK))

    text = download_10k.get_10k_filing_for_cik(1)

    assert text == FILING_TEXT
    assert (workdir / "sec_data" / "10K" / "10K_1_raw.txt").read_text() == FILING_TEXT
    assert not (workdir / "sec_data" / "10K_1_raw.txt").exists()


def test_run_loads_chunks_of_each_screened_ticker(workdir, sleeps, collection, monkeypatch):
    use_sec(monkeypatch, FakeSec())
    write_screen_results(workdir, "1,AAA,[1]\n2,BBB,[1]\n")

    download_10k.main()

    chunks = json.loads((workdir / "sec_data" / "10K" / "1.json").read_text())
    assert chunks == {"metadata": {"ticker": "AAA"}, "chunks": ["page one", "page two"]}
    assert [batch["ids"] for batch in collection.added] == [
        ["AAA-1-1", "AAA-1-2"],
        ["BBB-2-1", "BBB-2-2"],
    ]


def test_screen_result_with_zero_rows_does_not_crash(workdir, sleeps, collection, monkeypatch):
    sec = use_sec(monkeypatch, FakeSec())
    write_screen_results(workdir)

    download_10k.main()

    assert sec.requests == []
    assert collection.added == []


def test_missing_screen_results_exits_non_zero(workdir, sleeps, collection, monkeypatch):
    use_sec(monkeypatch, FakeSec())

    with pytest.raises(SystemExit) as exit_info:
        download_10k.main()

    assert exit_info.value.code not in (0, None)


def test_error_for_one_ticker_goes_to_error_file_and_run_continues(
    workdir, sleeps, collection, monkeypatch
):
    use_sec(monkeypatch, FakeSec())
    collection.fail_for = ("AAA",)
    write_screen_results(workdir, "1,AAA,[1]\n2,BBB,[1]\n")

    download_10k.main()

    assert [batch["ids"] for batch in collection.added] == [["BBB-2-1", "BBB-2-2"]]
    error_log = (workdir / "error.txt").read_text()
    assert "AAA" in error_log
    assert "BBB" not in error_log


def test_run_exits_non_zero_when_no_ticker_gets_a_10k(workdir, sleeps, collection, monkeypatch):
    use_sec(monkeypatch, FakeSec(status_code=403))
    write_screen_results(workdir, "1,AAA,[1]\n2,BBB,[1]\n")

    with pytest.raises(SystemExit) as exit_info:
        download_10k.main()

    assert exit_info.value.code not in (0, None)
    error_log = (workdir / "error.txt").read_text()
    assert "AAA" in error_log and "BBB" in error_log
    assert USER_AGENT not in error_log


class FakeEmbedding(chromadb.EmbeddingFunction):
    """An offline embedding function with no model download."""

    def __call__(self, input):
        """Gives a small vector for each text."""
        return [[float(len(text)), 1.0] for text in input]


@pytest.fixture
def real_collection(workdir, monkeypatch):
    """A real vector database collection in the temp directory."""
    client = chromadb.PersistentClient(
        path=str(workdir / "chroma_db"), settings=Settings(anonymized_telemetry=False)
    )

    class Client:
        """A client that opens the temp database with the offline embedding."""

        def __init__(self, path=None):
            """Accepts the path and does nothing."""
            pass

        def get_or_create_collection(self, name):
            """Gives the collection from the temp database."""
            return client.get_or_create_collection(name, embedding_function=FakeEmbedding())

    monkeypatch.setattr(download_10k.chromadb, "PersistentClient", Client)
    return Client().get_or_create_collection("10K-latest")


def write_chunks(workdir, cik, ticker, chunks):
    """Writes the page file of one filing."""
    directory = workdir / "sec_data" / "10K"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{cik}.json").write_text(
        json.dumps({"metadata": {"ticker": ticker}, "chunks": chunks})
    )


def test_new_10k_replaces_the_pages_of_the_last_run(workdir, real_collection):
    write_chunks(workdir, 1, "AAA", ["old one", "old two", "old three"])
    download_10k.load_to_vev(1, "AAA")
    write_chunks(workdir, 1, "AAA", ["new one", "new two"])
    download_10k.load_to_vev(1, "AAA")

    assert sorted(real_collection.get()["documents"]) == ["new one", "new two"]


def test_two_tickers_with_one_cik_each_get_documents(workdir, real_collection):
    write_chunks(workdir, 1, "GOOG", ["page one", "page two"])
    download_10k.load_to_vev(1, "GOOG")
    write_chunks(workdir, 1, "GOOGL", ["page one", "page two"])
    download_10k.load_to_vev(1, "GOOGL")

    for ticker in ("GOOG", "GOOGL"):
        found = real_collection.get(where={"ticker": ticker})
        assert len(found["ids"]) == 2
        assert {metadata["ticker"] for metadata in found["metadatas"]} == {ticker}


def test_run_loads_into_a_real_collection(workdir, sleeps, real_collection, monkeypatch):
    use_sec(monkeypatch, FakeSec())
    write_screen_results(workdir, "1,AAA,[1]\n")

    download_10k.main()

    assert sorted(real_collection.get()["documents"]) == ["page one", "page two"]


@pytest.mark.parametrize(
    "page_break",
    [
        '<hr style="page-break-after:always"/>',
        '<hr style="page-break-after:always"/><hr>',
        '<HR STYLE="PAGE-BREAK-AFTER: ALWAYS">',
        "<hr style='page-break-after: always;' />",
        '<hr size="3" style="color:#999999;page-break-after:always" noshade>',
        '<div style="page-break-before:always"></div>',
        '<p style="margin:0;page-break-after: always">&nbsp;</p>',
        '<div style="break-after:page"></div>',
        "<PAGE>",
    ],
)
def test_common_page_break_forms_split_the_filing(workdir, page_break):
    text = f"<DOCUMENT><TYPE>10-K<TEXT>page one{page_break}page two{page_break}</TEXT></DOCUMENT>"

    assert download_10k.chunk_10k_by_page(text, 1, "AAA") == ["page one", "page two"]


def test_long_page_is_split_on_paragraph_or_sentence_borders(workdir):
    sentence = "The company sells goods in many countries. "
    paragraph = sentence * 40
    page = "\n".join([paragraph.strip()] * 20)

    chunks = download_10k.chunk_10k_by_page(f"<TEXT>{page}</TEXT>", 1, "AAA")

    assert len(chunks) > 1
    assert max(len(chunk) for chunk in chunks) <= download_10k.MAX_CHUNK_CHARS
    assert all(chunk.endswith("countries.") for chunk in chunks)
    assert "".join(chunks).replace("\n", "").replace(" ", "") == page.replace("\n", "").replace(" ", "")


def test_text_with_no_border_is_still_split(workdir):
    chunks = download_10k.chunk_10k_by_page("x" * 20000, 1, "AAA")

    assert max(len(chunk) for chunk in chunks) <= download_10k.MAX_CHUNK_CHARS
    assert "".join(chunks) == "x" * 20000


def test_ticker_na_is_read_as_text(workdir, sleeps, collection, monkeypatch):
    use_sec(monkeypatch, FakeSec())
    write_screen_results(workdir, "1,NA,[1]\n")

    download_10k.main()

    assert [batch["metadatas"][0]["ticker"] for batch in collection.added] == ["NA"]


def test_every_sec_request_has_a_timeout_and_a_sleep(workdir, sleeps, monkeypatch):
    sec = use_sec(monkeypatch, FakeSec())

    download_10k.get_10k_filing_for_cik(1)

    assert [kwargs.get("timeout") for kwargs in sec.kwargs] == [30, 30, 30]
    assert len(sleeps) == 3


def search_rows(*rows):
    """Builds an SEC search page with one row for each filing."""
    body = "".join(
        f'<tr><td>{form}</td><td><a href="{link}">Documents</a></td></tr>' for form, link in rows
    )
    return f'<table class="tableFile2"><tr><th>Filings</th><th>Format</th></tr>{body}</table>'


AMENDMENT_LINK = "/Archives/edgar/data/1/000000000125000009/0000000001-25-000009-index.htm"


def test_original_10k_is_picked_before_an_amendment(workdir, sleeps, monkeypatch):
    search = search_rows(("10-K/A", AMENDMENT_LINK), ("10-K", ACCESSION_LINK))
    sec = use_sec(monkeypatch, FakeSec(search=search))

    assert download_10k.get_10k_filing_for_cik(1) is not None

    assert "0000000001-25-000001" in sec.requests[1][0]


def test_amendment_alone_is_not_picked(workdir, sleeps, monkeypatch):
    sec = use_sec(monkeypatch, FakeSec(search=search_rows(("10-K/A", AMENDMENT_LINK))))

    assert download_10k.get_10k_filing_for_cik(1) is None
    assert len(sec.requests) == 1


def test_10k405_is_the_fallback_when_no_plain_10k_exists(workdir, sleeps, monkeypatch):
    search = search_rows(("10-K405/A", AMENDMENT_LINK), ("10-K405", ACCESSION_LINK))
    sec = use_sec(monkeypatch, FakeSec(search=search))

    assert download_10k.get_10k_filing_for_cik(1) is not None

    assert "0000000001-25-000001" in sec.requests[1][0]


SUBMISSION = (
    "<SEC-DOCUMENT>header\n"
    "<DOCUMENT>\n<TYPE>EX-21\n<SEQUENCE>1\n<TEXT>\nlist of subsidiaries\n</TEXT>\n</DOCUMENT>\n"
    "<DOCUMENT>\n<TYPE>10-K/A\n<SEQUENCE>2\n<TEXT>\namended report\n</TEXT>\n</DOCUMENT>\n"
    "<DOCUMENT>\n<TYPE>10-K\n<SEQUENCE>3\n<TEXT>\nannual report\n</TEXT>\n</DOCUMENT>\n"
    "<DOCUMENT>\n<TYPE>EX-99\n<SEQUENCE>4\n<TEXT>\npress release\n</TEXT>\n</DOCUMENT>\n"
)


def test_chunks_come_from_the_document_with_type_10k(workdir):
    assert download_10k.chunk_10k_by_page(SUBMISSION, 1, "AAA") == ["annual report"]


def test_raw_file_holds_only_the_10k_document(workdir, sleeps, monkeypatch):
    use_sec(monkeypatch, FakeSec(filing=SUBMISSION))

    download_10k.get_10k_filing_for_cik(1)

    raw = (workdir / "sec_data" / "10K" / "10K_1_raw.txt").read_text()
    assert "annual report" in raw
    assert "press release" not in raw and "list of subsidiaries" not in raw
