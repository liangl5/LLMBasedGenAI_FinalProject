# Running the Experiments on Google Cloud

This guide sets up one Google Cloud VM that runs our experiments with Gemini on Vertex AI, billed to your own course
credit. Every team member follows it once on their own GCP project; the final test runs are then split across the three
VMs (see [step 9](#9-run-your-share-of-the-experiments)).

- **Time:** about 1 hour, mostly waiting for installs and image downloads.
- **Cost of setup:** under $1 (VM hours plus one tiny model call). No experiment runs until step 9.
- **Where each command runs:** 💻 = your laptop terminal, ☁️ = inside the VM (after `gcloud compute ssh`).
- Commands are written for macOS/Linux. On Windows, run the 💻 commands in the Google Cloud SDK Shell or WSL.

Replace these placeholders everywhere:

| Placeholder | Meaning | Example |
|---|---|---|
| `<PROJECT_ID>` | The ID (not the name) of the GCP project you create in step 2 | `mabench-zz1234` |
| `<UNI>` | Your Columbia UNI, used only to make names unique | `zz1234` |

---

## 0. Why a VM, and what it costs

SWE-bench evaluates each issue inside an x86-64 Docker image of the Django repository at the right commit. These
images are large (about 3 GB each) and do not run well on Apple Silicon laptops, so everything runs on a VM.

| Item | Price | Notes |
|---|---|---|
| VM `e2-standard-8` (8 vCPU, 32 GB) | about $0.30 per hour while running | Stop it when idle (step 10) |
| 250 GB balanced disk | about $0.80 per day, even when the VM is stopped | Deleted only if you delete the VM |
| Cloud NAT | a few cents per day plus data processed | Needed because the VM has no public IP |
| Gemini `gemini-3.8-flash` | $1.50 per 1M input tokens, $7.50 per 1M output, cached input $0.15 | Thinking tokens count as output |

In our dev runs a 400k-token run cost about $0.50 on average, and an 800k-token run is expected to cost about $0.75.
One third of the final experiment is about $60 to $70, inside a $100 credit. The dry-run "estimate" assumes every run
uses its whole budget with no cache hits, so it is much higher than what is actually spent.

## 1. Redeem the course credit 💻 (browser)

1. Open the redemption link from the TA's email and sign in with your **Columbia Google account**.
2. Enter your coupon code. A billing account named like "Billing Account for Education" is created with $100.
3. Open [Billing → Credits](https://console.cloud.google.com/billing) and confirm the $100 credit and its expiry date.

Never paste the coupon code into the repository, a chat, or a commit.

## 2. Create a project and a budget alert 💻 (browser)

1. In the [Cloud Console](https://console.cloud.google.com/), click the project picker → **New project**.
   Name it e.g. `mabench-<UNI>`, and choose the education billing account. **Write down the project ID** shown under
   the name; this is `<PROJECT_ID>`.
2. Open **Billing → Budgets & alerts → Create budget**:
   - Name `mabench`, Projects: your new project.
   - Amount: **Specified amount, 80**.
   - Alert thresholds 50%, 90%, 100% → **Finish**.

The budget only sends emails; it does not stop spending. The hard limit is the `--usd-cap` flag of our runner.

## 3. Install and configure gcloud on your laptop 💻

Install the Google Cloud SDK if you do not have it: <https://cloud.google.com/sdk/docs/install>.

Our code looks for a gcloud configuration named **`genai-final`**, so create exactly that name:

```bash
gcloud config configurations create genai-final
```

```bash
gcloud auth login
```

A browser opens; choose your Columbia account. Then:

```bash
gcloud config set project <PROJECT_ID>
```

```bash
gcloud config set compute/zone us-east4-c
```

Enable the four APIs we need (takes about a minute):

```bash
gcloud services enable compute.googleapis.com aiplatform.googleapis.com iap.googleapis.com
```

Check the result. You should see your Columbia email, your project, zone `us-east4-c`, and
`Your active configuration is: [genai-final]`:

```bash
gcloud config list
```

Confirm the project bills the education account (`billingEnabled: true` and the education account's ID):

```bash
gcloud billing projects describe <PROJECT_ID>
```

## 4. Network: NAT instead of a public IP 💻

Columbia's organization policy (`constraints/compute.vmExternalIpAccess`) forbids VMs with a public IP. Without one, the
VM cannot reach Docker Hub, GitHub, or PyPI unless we add a Cloud NAT, and we connect to it through IAP instead of
plain SSH.

```bash
gcloud compute routers create mabench-router --network=default --region=us-east4
```

```bash
gcloud compute routers nats create mabench-nat --router=mabench-router --region=us-east4 --auto-allocate-nat-external-ips --nat-all-subnet-ip-ranges
```

Allow IAP to reach port 22 on the VM. If this says the rule already exists, that is fine:

```bash
gcloud compute firewall-rules create allow-iap-ssh --network=default --direction=INGRESS --allow=tcp:22 --source-ranges=35.235.240.0/20
```

## 5. Create the VM 💻

```bash
gcloud compute instances create mabench-vm --zone=us-east4-c --machine-type=e2-standard-8 --image-family=ubuntu-2204-lts --image-project=ubuntu-os-cloud --boot-disk-size=250GB --boot-disk-type=pd-balanced --no-address --scopes=cloud-platform
```

- `--no-address`: no public IP, as required by the policy above.
- `--scopes=cloud-platform`: lets the VM call Vertex AI.
- If `us-east4-c` has no capacity, try `us-east4-a` (and use that zone in every later command).

Connect. The first time, gcloud creates an SSH key and asks for a passphrase (you may leave it empty):

```bash
gcloud compute ssh mabench-vm --tunnel-through-iap
```

If you get `failed to connect to backend` or `Failed to connect to port 22` right after creating or starting the VM,
the VM is still booting: wait 30 to 60 seconds and try again.

## 6. Install the software ☁️

All commands in this step run inside the VM.

Confirm the NAT works. Any HTTP status line (for example `HTTP/2 401`) means the internet is reachable; a timeout
means step 4 is missing:

```bash
curl -sI https://registry-1.docker.io | head -1
```

Install Docker, Python tools, git, and tmux. If a purple "Daemons using outdated libraries" dialog appears, press
Enter to accept the default:

```bash
sudo apt-get update && sudo apt-get install -y docker.io python3-venv python3-pip git tmux && sudo usermod -aG docker $USER
```

**Log out and back in** so the Docker group membership takes effect:

```bash
exit
```

```bash
gcloud compute ssh mabench-vm --tunnel-through-iap
```

Docker must now work without `sudo`:

```bash
docker run --rm hello-world
```

Clone the repository and install it with the test and evaluation extras (Ubuntu 22.04 ships Python 3.10, which is what
we use):

```bash
git clone https://github.com/liangl5/LLMBasedGenAI_FinalProject.git && cd LLMBasedGenAI_FinalProject
```

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev,eval]"
```

The dataset manifest (`data/manifest.json`) is part of the repository, so nothing else needs to be downloaded for
runs. Scoring downloads the official SWE-bench data automatically.

## 7. Configure gcloud and the environment on the VM ☁️

The VM has gcloud preinstalled. Our code gets its Gemini access token from the gcloud configuration `genai-final`.
On the VM, that configuration must use the **VM's own service account**, not your Columbia login: Columbia accounts
must sign in again every so often, and when that login expires in the middle of an experiment, every running issue
fails (this happened to us after about 7 hours). The service account never needs a new sign-in.

```bash
gcloud config configurations create genai-final && gcloud config set project <PROJECT_ID>
```

```bash
SA=$(curl -s -H "Metadata-Flavor: Google" http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email) && echo $SA && gcloud config set account $SA
```

The printed account looks like `123456789-compute@developer.gserviceaccount.com`. Do **not** run `gcloud auth login`
on the VM; it would switch the configuration back to your personal login.

If the Gemini check in step 8c later returns HTTP 403 (`PERMISSION_DENIED`), give the service account access to
Vertex AI from your laptop 💻, replacing `<SA>` with the printed account, and retry after a minute:

```bash
gcloud projects add-iam-policy-binding <PROJECT_ID> --member=serviceAccount:<SA> --role=roles/aiplatform.user
```

Set the environment variables once; they load automatically at every login. `MABENCH_PROJECT` is the **only** project
that paid runs are allowed to bill, so a typo here makes runs refuse to start rather than bill the wrong project:

```bash
echo 'export MABENCH_PROJECT=<PROJECT_ID>' >> ~/.bashrc && echo 'export PYTHONDONTWRITEBYTECODE=1' >> ~/.bashrc && echo 'cd ~/LLMBasedGenAI_FinalProject && source .venv/bin/activate' >> ~/.bashrc && source ~/.bashrc
```

## 8. Verify everything before spending ☁️

**a. Offline tests** (no model calls, no cost). The last line should say `passed` with no failures:

```bash
python -m pytest -q
```

**b. Real Docker test.** Downloads one 2.9 GB Django image and runs the tools inside it; no model calls:

```bash
MABENCH_DOCKER=docker python -m pytest -q tests/test_docker_integration.py
```

Expected: `2 passed`.

**c. One tiny Gemini call** (costs less than $0.001). Replace `<PROJECT_ID>` first:

```bash
curl -s -X POST -H "Authorization: Bearer $(CLOUDSDK_ACTIVE_CONFIG_NAME=genai-final gcloud auth print-access-token)" -H "Content-Type: application/json" "https://aiplatform.googleapis.com/v1/projects/<PROJECT_ID>/locations/global/publishers/google/models/gemini-3.8-flash:generateContent" -d '{"contents":[{"role":"user","parts":[{"text":"Say OK"}]}]}' | head -c 400
```

You should see `"text"` and `OK` in the output. See [Troubleshooting](#troubleshooting) for errors.

**d. Dry run** (no model calls). Prints how many runs a command would start and the worst-case cost:

```bash
python -m mabench.run --split dev --systems single --per-category 1 --budgets 400000 --exp results/dryrun --model gemini-3.8-flash --usd-in 1.50 --usd-out 7.50 --usd-cached 0.15
```

When a–d all work, tell Haotian in the group chat. **Then stop the VM** (step 10); do not leave it running while you
wait for the experiment to be frozen.

## 9. Run your share of the experiments ☁️

Wait for the go-ahead in the group chat. Before the test runs, the code is frozen at the git tag `v3-frozen`, and
every result records its git commit and prompt version, so results from different code cannot be mixed by accident.

Update to the frozen code. The run refuses to start if the working tree has local changes:

```bash
git fetch --tags && git checkout v3-frozen && git status --short
```

Start a tmux session so the run keeps going after you disconnect:

```bash
tmux new -s run
```

Inside tmux, run the command posted in the group chat. It will look like this; `--shard K/3` picks your part of the
issues (K is posted in the group chat; the three parts are disjoint and each has the same mix of single-file and
multi-file issues):

```bash
MABENCH_CREDIT_CONFIRMED=1 python -m mabench.run --split test --systems single baseline improved --budgets 400000 800000 --shard <K>/3 --exp results/final --model gemini-3.8-flash --usd-in 1.50 --usd-out 7.50 --usd-cached 0.15 --usd-cap 75 --paid --docker docker --workers 4 && python -m mabench.evaluate results/final
```

- `MABENCH_CREDIT_CONFIRMED=1` is a deliberate safety switch: without it no paid call is made.
- `--usd-cap 75` stops the run before it spends more than $75 of your credit.
- Leave tmux with **Ctrl+b, then d**. The run continues; you can close your laptop.
- Re-attach later with `tmux attach -t run`.
- If the run stops for any reason, rerun the **same** command: finished issues are skipped and the spending log keeps
  the cap across restarts.

Check progress from your laptop 💻 without logging in:

```bash
gcloud compute ssh mabench-vm --tunnel-through-iap --command 'cd ~/LLMBasedGenAI_FinalProject; echo "finished: $(ls results/final/*/*/*/result.json 2>/dev/null | wc -l)"; echo "containers: $(docker ps -q | wc -l)"; awk -F"\"usd\": " "{split(\$2,a,\"}\"); s+=a[1]} END {printf \"spent: \$%.2f\n\", s}" results/final/spend.jsonl 2>/dev/null'
```

Healthy: `finished` grows over time and `containers` is about 4 while the run is going.

When it finishes, pack the results and copy them to your laptop 💻, then send the archive to Haotian:

```bash
gcloud compute ssh mabench-vm --tunnel-through-iap --command 'cd ~/LLMBasedGenAI_FinalProject && tar czf ~/final_shard.tgz results/final && sha256sum ~/final_shard.tgz'
```

```bash
gcloud compute scp mabench-vm:~/final_shard.tgz . --tunnel-through-iap
```

Send the printed sha256 along with the file so we can check it arrived intact.

## 10. Stop the VM whenever you are not running ☁️ / 💻

A running VM costs money every hour. Stop it from your laptop:

```bash
gcloud compute instances stop mabench-vm
```

Check the state (`TERMINATED` means stopped; only the disk is billed):

```bash
gcloud compute instances list
```

Start it again later; wait about a minute before connecting:

```bash
gcloud compute instances start mabench-vm
```

After the project is over and the results are safely copied, delete everything to stop the disk charge:

```bash
gcloud compute instances delete mabench-vm && gcloud compute routers delete mabench-router --region=us-east4
```

## Disk space

Each issue's Docker image is about 3 GB. If `df -h /` shows less than 30 GB free, remove images that are not in use
(this does not touch results):

```bash
docker image prune -a -f
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `Constraint constraints/compute.vmExternalIpAccess violated` when creating the VM | You left out `--no-address`. |
| `failed to connect to backend` / `Failed to connect to port 22` | VM still booting: wait a minute. If it persists, check the firewall rule in step 4. |
| `not authorized` from IAP | Usually transient; retry. Otherwise make sure you are the project owner and IAP is enabled (step 3). |
| `curl` to Docker Hub times out | The NAT from step 4 is missing or in another region than the VM. |
| `permission denied ... docker.sock` | You did not log out and back in after `usermod` (step 6). |
| `Reauthentication required` / `Token has been expired or revoked` on the **laptop** | Run `gcloud auth login` on the laptop. The run on the VM is not affected. |
| `error.json` with `CalledProcessError: ... gcloud auth print-access-token` | The VM is using a personal login that expired. Redo the service-account commands in step 7, then rerun the same command: only the failed issues run again. |
| Vertex HTTP 404 for the model | Use exactly `gemini-3.8-flash` with location `global`; the 2.5 models return 404 in our projects. |
| Vertex HTTP 403 | The Vertex AI API is not enabled, or `<PROJECT_ID>` in the URL is wrong. |
| Vertex HTTP 429 | Rate limit; the runner retries automatically. If it keeps happening, lower `--workers` to 3. |
| `paid calls are locked` | `MABENCH_CREDIT_CONFIRMED=1` is missing from the command. |
| `refusing project` | `MABENCH_PROJECT` is not set or does not match; check `echo $MABENCH_PROJECT`. |
| Run refuses because the tree is dirty | `git status --short` shows changes; discard them with `git checkout -- .` (results are ignored by git and safe). |
| `ImportError` or old behavior after `git pull` | `pip install -e ".[dev,eval]"` again inside the venv. |

If something else fails, paste the full command and output into the group chat.
