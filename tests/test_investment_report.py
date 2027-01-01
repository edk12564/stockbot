"""Tests for step 6: the investment report for each screened ticker."""
import pytest

import investment_report

SCREEN_HEADER = "cik,ticker,operating_cash_flow_last_10years\n"
REPORTS_DIR = "sec_data/screened_company_investment_reports"


class FakeOllama:
    """A local model client that gives a short fixed report."""

    instances = []
    fail_generate = False
    empty_for = None

    def __init__(self, host=None, **kwargs):
        """Records the host and starts empty request logs."""
        self.host = host
        self.prompts = []
        self.options = []
        FakeOllama.instances.append(self)

    def generate(self, model, prompt, stream=False, **kwargs):
        """Records the request and gives a report, an empty reply, or an error."""
        if FakeOllama.fail_generate and prompt != "Test":
            raise ConnectionError("ollama is down")
        if prompt == "Test":
            return {"response": "ok"}
        self.prompts.append(prompt)
        self.options.append(kwargs.get("options"))
        if FakeOllama.empty_for and f"report for {FakeOllama.empty_for} " in prompt:
            return {"response": "  \n"}
        return {"response": f"# Report {len(self.prompts)}"}


class FakeCollection:
    """A vector database collection that gives one page for each query."""

    no_chunks_for = ()
    same_page = False
    page_text = "10-K page text"
    wheres = []

    def query(self, query_texts, n_results, where):
        """Records the filter and gives the pages of the ticker."""
        FakeCollection.wheres.append(where)
        count = len(query_texts)
        if where["ticker"] in FakeCollection.no_chunks_for:
            empty = [[] for _ in range(count)]
            return {"ids": empty, "documents": empty, "metadatas": empty, "distances": empty}
        return {
            "ids": [
                [f"{where['ticker']}-{0 if FakeCollection.same_page else i}"] for i in range(count)
            ],
            "documents": [[f"{FakeCollection.page_text} {i}"] for i in range(count)],
            "metadatas": [[{"page": "1", "ticker": where["ticker"]}] for _ in range(count)],
            "distances": [[0.1 * (i + 1)] for i in range(count)],
        }


class FakeChroma:
    """A vector database client that gives the fake collection."""

    def __init__(self, path=None):
        """Accepts the path and does nothing."""
        pass

    def get_collection(self, name):
        """Gives the fake collection."""
        return FakeCollection()


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """An empty work directory with fake model and database clients."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("REPORT_MAX_TICKERS", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.delenv("OLLAMA_NUM_CTX", raising=False)
    FakeOllama.instances = []
    FakeOllama.fail_generate = False
    FakeOllama.empty_for = None
    FakeCollection.no_chunks_for = ()
    FakeCollection.same_page = False
    FakeCollection.page_text = "10-K page text"
    FakeCollection.wheres = []
    monkeypatch.setattr(investment_report.ollama, "Client", FakeOllama)
    monkeypatch.setattr(investment_report.chromadb, "PersistentClient", FakeChroma)
    return tmp_path


def write_screen(workdir, tickers, with_fundamentals=None):
    """Writes the screener outputs: the result file and one file for each ticker."""
    fundamentals_dir = workdir / "sec_data" / "screened_company_fundamentals"
    fundamentals_dir.mkdir(parents=True, exist_ok=True)
    rows = ""
    for number, ticker in enumerate(tickers, 1):
        rows += f"{number},{ticker},[1]\n"
        if with_fundamentals is None or ticker in with_fundamentals:
            (fundamentals_dir / f"{ticker}.csv").write_text(SCREEN_HEADER + f"{number},{ticker},[1]\n")
    (workdir / "sec_data" / "screen_results.csv").write_text(SCREEN_HEADER + rows)


def report_names(workdir):
    """Lists the names of the report files."""
    return sorted(path.name for path in (workdir / REPORTS_DIR).iterdir())


def test_writes_a_report_for_every_screened_ticker(workdir):
    write_screen(workdir, ["AAA", "BBB", "CCC"])

    investment_report.main()

    assert report_names(workdir) == [
        "AAA_investment_report.md",
        "BBB_investment_report.md",
        "CCC_investment_report.md",
    ]
    assert (workdir / REPORTS_DIR / "AAA_investment_report.md").read_text().startswith("# Report")


def test_report_max_tickers_limits_the_run(workdir, monkeypatch):
    write_screen(workdir, ["AAA", "BBB", "CCC"])
    monkeypatch.setenv("REPORT_MAX_TICKERS", "2")

    investment_report.main()

    assert report_names(workdir) == ["AAA_investment_report.md", "BBB_investment_report.md"]


def test_empty_report_max_tickers_means_no_limit(workdir, monkeypatch):
    write_screen(workdir, ["AAA", "BBB", "CCC"])
    monkeypatch.setenv("REPORT_MAX_TICKERS", "")

    investment_report.main()

    assert len(report_names(workdir)) == 3


def test_invalid_report_max_tickers_exits_non_zero(workdir, monkeypatch):
    write_screen(workdir, ["AAA"])
    monkeypatch.setenv("REPORT_MAX_TICKERS", "many")

    with pytest.raises(SystemExit) as exit_info:
        investment_report.main()

    assert exit_info.value.code not in (0, None)


def test_ollama_client_uses_ollama_host(workdir, monkeypatch):
    write_screen(workdir, ["AAA"])
    monkeypatch.setenv("OLLAMA_HOST", "http://ollama:11434")

    investment_report.main()

    assert FakeOllama.instances
    assert {client.host for client in FakeOllama.instances} == {"http://ollama:11434"}
    assert any("AAA" in prompt for client in FakeOllama.instances for prompt in client.prompts)


def test_screen_result_with_zero_rows_does_not_crash(workdir):
    write_screen(workdir, [])

    investment_report.main()

    assert all(client.prompts == [] for client in FakeOllama.instances)


def test_missing_screen_results_exits_non_zero(workdir):
    with pytest.raises(SystemExit) as exit_info:
        investment_report.main()

    assert exit_info.value.code not in (0, None)


def test_error_for_one_ticker_goes_to_error_file_and_run_continues(workdir):
    write_screen(workdir, ["AAA", "BBB"], with_fundamentals=["BBB"])

    investment_report.main()

    assert report_names(workdir) == ["BBB_investment_report.md"]
    error_log = (workdir / "error.txt").read_text()
    assert "AAA" in error_log
    assert "BBB" not in error_log


def test_run_exits_non_zero_when_ollama_fails_for_every_ticker(workdir):
    write_screen(workdir, ["AAA", "BBB"])
    FakeOllama.fail_generate = True

    with pytest.raises(SystemExit) as exit_info:
        investment_report.main()

    assert exit_info.value.code not in (0, None)
    assert report_names(workdir) == []
    error_log = (workdir / "error.txt").read_text()
    assert "AAA" in error_log and "BBB" in error_log


def sent(index=0):
    """Gives the prompt and the options of one report request."""
    client = FakeOllama.instances[-1]
    return client.prompts[index], client.options[index]


def test_request_sets_num_ctx_to_the_default(workdir):
    write_screen(workdir, ["AAA"])

    investment_report.main()

    assert sent()[1] == {"num_ctx": 16384}


def test_request_sets_num_ctx_from_the_env_variable(workdir, monkeypatch):
    write_screen(workdir, ["AAA"])
    monkeypatch.setenv("OLLAMA_NUM_CTX", "8192")

    investment_report.main()

    assert sent()[1] == {"num_ctx": 8192}


def test_invalid_num_ctx_exits_non_zero(workdir, monkeypatch):
    write_screen(workdir, ["AAA"])
    monkeypatch.setenv("OLLAMA_NUM_CTX", "big")

    with pytest.raises(SystemExit) as exit_info:
        investment_report.main()

    assert exit_info.value.code not in (0, None)


def test_prompt_fits_the_context_and_dropped_chunks_are_logged(workdir, monkeypatch, capsys):
    write_screen(workdir, ["AAA"])
    monkeypatch.setenv("OLLAMA_NUM_CTX", "4096")
    FakeCollection.page_text = "p" * 3000

    investment_report.main()

    prompt = sent()[0]
    assert len(prompt) <= (4096 - 2000) * 4
    kept = prompt.count("## From Page")
    assert 1 <= kept < 10
    assert f"Dropped {10 - kept} of 10 chunks" in capsys.readouterr().out
    assert "p" * 3000 + " 0" in prompt


def test_prompt_text_is_not_cut_when_it_fits(workdir, capsys):
    write_screen(workdir, ["AAA"])

    investment_report.main()

    assert sent()[0].count("## From Page") == 10
    assert "Dropped 0 of 10 chunks" in capsys.readouterr().out
    assert sent()[0].rstrip().endswith("verifiable facts about AAA.")


def test_one_page_for_several_queries_occurs_one_time(workdir):
    write_screen(workdir, ["AAA"])
    FakeCollection.same_page = True

    investment_report.main()

    assert sent()[0].count("## From Page") == 1


def test_retrieval_filters_by_ticker(workdir):
    write_screen(workdir, ["AAA", "BBB"])

    investment_report.main()

    assert FakeCollection.wheres == [{"ticker": "AAA"}, {"ticker": "BBB"}]


def test_ticker_with_no_chunks_is_an_error(workdir):
    write_screen(workdir, ["AAA", "BBB"])
    FakeCollection.no_chunks_for = ("AAA",)

    investment_report.main()

    assert report_names(workdir) == ["BBB_investment_report.md"]
    error_log = (workdir / "error.txt").read_text()
    assert "AAA" in error_log and "BBB" not in error_log


def test_empty_model_response_is_an_error(workdir):
    write_screen(workdir, ["AAA", "BBB"])
    FakeOllama.empty_for = "AAA"

    investment_report.main()

    assert report_names(workdir) == ["BBB_investment_report.md"]
    error_log = (workdir / "error.txt").read_text()
    assert "AAA" in error_log and "BBB" not in error_log


def test_run_exits_non_zero_when_every_response_is_empty(workdir):
    write_screen(workdir, ["AAA"])
    FakeOllama.empty_for = "AAA"

    with pytest.raises(SystemExit) as exit_info:
        investment_report.main()

    assert exit_info.value.code not in (0, None)


def test_ticker_na_is_read_as_text(workdir):
    write_screen(workdir, ["NA", "BBB"])

    investment_report.main()

    assert report_names(workdir) == ["BBB_investment_report.md", "NA_investment_report.md"]


def test_ticker_that_is_not_safe_for_a_path_is_skipped_and_logged(workdir):
    write_screen(workdir, ["AAA", "BRK.B", "BF-B"])
    screen = workdir / "sec_data" / "screen_results.csv"
    screen.write_text(screen.read_text() + "8,../../evil,[1]\n9,,[1]\n10,A B,[1]\n")

    investment_report.main()

    assert report_names(workdir) == [
        "AAA_investment_report.md",
        "BF-B_investment_report.md",
        "BRK.B_investment_report.md",
    ]
    assert not list(workdir.rglob("*evil*"))
    assert len(FakeOllama.instances[-1].prompts) == 3
    error_log = (workdir / "error.txt").read_text()
    assert "../../evil" in error_log and "A B" in error_log
