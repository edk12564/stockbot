# Deploy: monthly run on one Compute Engine machine

An instance schedule starts the machine one time each month.
At boot, `boot_run.py` runs `docker compose run --rm --build --name stockbot pipeline` and then shuts the machine down.
`--build` builds the image again, so the run uses the code from the last `copy-files`.
Before the run, `boot_run.py` runs `docker rm -f stockbot`. This removes a container that a hard stop left.
The `model` service in `compose.yaml` pulls the model that `OLLAMA_MODEL` in `.env` names. The setup has no step for the model.
The email is the result. The log is `/opt/stockbot/boot_run.log` on the machine.

All scripts are Python. They use the standard library only.

| File | Where it runs | What it does |
|---|---|---|
| `gce_setup.py` | your computer | Builds and runs the `gcloud` commands for the setup. |
| `boot_run.py` | the machine | Runs the pipeline at boot, then shuts the machine down. |

## Before you start

- Install the `gcloud` CLI and log in.
- Fill in `.env` at the repo root.
- Give the Compute Engine service agent the permission to start the machine.
  The agent is `service-PROJECT_NUMBER@compute-system.iam.gserviceaccount.com`.
  It needs `compute.instances.start`. The role `roles/compute.instanceAdmin.v1` has this permission.
  Without it, the `schedule` step fails.

## Set up

Run the commands from the repo root.

1. Do a dry run. It prints the commands and changes nothing.

   ```bash
   python3 deploy/gce_setup.py all --project MY_PROJECT --zone us-central1-a
   ```

2. Read the commands.
3. Apply.

   ```bash
   python3 deploy/gce_setup.py all --project MY_PROJECT --zone us-central1-a --apply
   ```

The script stops at the first command that fails. Correct the problem, then run that step again:

```bash
python3 deploy/gce_setup.py install-docker --project MY_PROJECT --zone us-central1-a --apply
```

The first SSH command can fail if the machine is not ready. Wait one minute, then run the step again.

Steps, in order: `create-vm`, `install-docker`, `copy-files`, `copy-env`, `install-cron`, `schedule`, `stop-vm`.

`create-vm` makes the machine with no service account and no scopes.
Code on the machine gets no project token from the metadata server.
No step needs that account. Each `gcloud` command runs on your computer.

Do not run `create-vm` again for a machine that exists. The command fails.

Flags with defaults:

| Flag | Default |
|---|---|
| `--instance` | `stockbot` |
| `--machine-type` | `e2-standard-4` (4 CPUs, 16 GB) |
| `--image-family` | `debian-12` |
| `--disk-size-gb` | `50` |
| `--start-schedule` | `0 6 1 * *` (day 1 of the month at 06:00) |
| `--timezone` | `UTC` |

Run `python3 deploy/gce_setup.py --help` for the full text.

## Secrets

`copy-env` copies `.env` to `/opt/stockbot/.env` with mode `600`.
The script does not read or print the content of `.env`.

## HOLD file: manual work on the machine

Each start runs the pipeline and then shuts the machine down.

| Result of the run | Shutdown |
|---|---|
| Exit code 0 | immediately |
| Exit code not 0, or Docker is not ready | 15 minutes later |

After a failure, you have 15 minutes to connect and make the HOLD file.
The command `sudo shutdown -c` on the machine cancels a shutdown that waits.
`boot_run.log` shows which case applied.

The HOLD file stops the run and the shutdown. Put it in place before the machine stops, for example during the setup.

1. Make the file while the machine runs:

   ```bash
   gcloud compute ssh stockbot --project MY_PROJECT --zone us-central1-a --command "touch /opt/stockbot/HOLD"
   ```

2. Start the machine later. It does not run the pipeline and it stays on.
3. Do the work.
4. Remove the file and stop the machine:

   ```bash
   gcloud compute ssh stockbot --project MY_PROJECT --zone us-central1-a --command "rm /opt/stockbot/HOLD"
   gcloud compute instances stop stockbot --project MY_PROJECT --zone us-central1-a
   ```

Do not leave the HOLD file in place. The machine then stays on after each monthly start and costs money.

## Update the code or the secrets

```bash
python3 deploy/gce_setup.py copy-files --project MY_PROJECT --zone us-central1-a --apply
python3 deploy/gce_setup.py copy-env --project MY_PROJECT --zone us-central1-a --apply
```

The machine must be on for these steps. Use the HOLD file.

`copy-files` first removes the directories `src`, `ingest`, and `deploy` in `/opt/stockbot`.
Then it sends a clean copy, so a file that you deleted on your computer does not stay on the machine.
It does not send `__pycache__`, `.pytest_cache`, or `*.pyc`.
It does not remove or send `.env`, `sec_data`, or `chroma_db`.
The next run builds the image again from the new files.

## Delete the resources

Use the region of the zone. For `us-central1-a`, the region is `us-central1`.

```bash
gcloud compute instances remove-resource-policies stockbot --project MY_PROJECT --zone us-central1-a --resource-policies stockbot-monthly-start
gcloud compute resource-policies delete stockbot-monthly-start --project MY_PROJECT --region us-central1
gcloud compute instances delete stockbot --project MY_PROJECT --zone us-central1-a
```

The last command also deletes the boot disk and the files in `sec_data/` on it.

## Tests

```bash
uv run pytest tests/test_deploy.py
```

The tests use fakes. They do not run `gcloud`, `docker`, or `shutdown`.
