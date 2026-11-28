# Oracle Always Free preflight

Budget is INR 0. This runbook separates signup review, capacity reporting, VM/storage provisioning, database creation, Funnel exposure, and Vercel deployment. A provider dashboard showing a selectable shape is not evidence of live host capacity. No capacity report was run because an authenticated OCI tenancy and its home region were not available in this workspace.

## Manual gate 1 — Review signup and verification

1. If you already have an Oracle Free Tier account, use it. Oracle permits one Free Trial or Always Free account per person. Confirm the existing home region in the signed-in Console.
2. Otherwise, open [Oracle Cloud Free Tier India](https://www.oracle.com/in/cloud/free/) and start signup with country India. Complete email verification directly with Oracle.
3. Inspect the Home Region picker. Oracle lists India West (Mumbai, `ap-mumbai-1`) and India South (Hyderabad, `ap-hyderabad-1`), each with one availability domain. Signup may offer a subset. Home region cannot be changed after signup and Always Free compute and block storage must be in it. Stop before final submission if the region or the verification terms are unacceptable.
4. Review Oracle's card screen before entering payment details. Oracle describes a verification authorization hold, usually released by the bank in three to five days. It does not publish a fixed INR amount in its India FAQ. A temporary hold can reduce the available balance. Card details, OTP and passwords belong only on Oracle's or the bank's official pages. Stop if the account flow requires a paid subscription, Pay As You Go, or an unacceptable hold.
5. If you accept the verification terms, complete Oracle's remaining account steps yourself. The label “Start my free trial” is the signup flow. Ignore any promotional credit and use only resources visibly marked Always Free.

[Oracle India FAQ](https://www.oracle.com/in/cloud/free/faq/) · [Official signup steps](https://docs.oracle.com/en-us/iaas/Content/GSG/Tasks/signingup_topic-Sign_Up_for_Free_Oracle_Cloud_Promotion.htm) · [Region list](https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm)

## Manual gate 2 — Capacity report after sign-in

With the owner's approval, open OCI Cloud Shell in the home region. It is preauthenticated and free within its tenancy limits. The following commands obtain an availability domain and request a capacity report. They do not launch, reserve, or change a VM or disk. Set the home region to the actual value from the Console. Keep the root-compartment OCID in your own shell.

```bash
REGION=ap-mumbai-1
read -r -p 'Root compartment OCID: ' ROOT_OCID
oci iam availability-domain list --region "$REGION" --compartment-id "$ROOT_OCID" \
  --query 'data[].name' --output table
read -r -p 'Availability domain exactly as shown: ' AD
oci compute compute-capacity-report create --region "$REGION" \
  --availability-domain "$AD" --compartment-id "$ROOT_OCID" \
  --shape-availabilities '[{"instanceShape":"VM.Standard.A1.Flex","instanceShapeConfig":{"ocpus":2,"memoryInGBs":4}}]' \
  --query 'data."shape-availabilities"[].{status:"availability-status",count:"available-count"}' --output table
```

Share only the region and report status/count. An available count of at least one is a point-in-time result. If Oracle reports out of capacity, stop and retry later on the same eligible home-region account. For permission or unsupported errors, record the sanitized error and stop. Keep Oracle account identifiers and screenshots with private information out of chat.

[OCI Cloud Shell](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/cloudshellintro.htm) · [Capacity report CLI](https://docs.oracle.com/en-us/iaas/tools/oci-cli/latest/oci_cli_docs/cmdref/compute/compute-capacity-report/create.html)

## Manual gate 3 — Review resources before creating anything

Target one eligible Ubuntu Arm64 VM using A1.Flex, 2 OCPUs and 4 GB RAM. At 744 hours it consumes 1,488 OCPU-hours and 2,976 GB-hours, within 1,500 and 9,000 monthly allowances if other tenancy usage leaves room. A 50 GB boot volume and 50 GB data volume use 100 GB of the 200 GB combined allowance. Keep the volume in the home region and attach it in the compatible availability domain. Verify the Always Free labels, current service usage and price estimate before submitting the VM and data volume. Keep SSH restricted to the operator and omit public container-port ingress. Never upgrade or select a trial-only resource.

[Oracle Always Free allowances](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

## Runbook for later approvals

These commands are for an approved Ubuntu 24.04 Arm64 VM after a durable OCI volume, a fresh Neon Free database and the separate backend deployment are approved. Follow [Docker's official Ubuntu Arm64 installation](https://docs.docker.com/engine/install/ubuntu/) for the Engine and Compose plugin. Identify and mount the approved dedicated volume at `/srv/askmydocs` using Oracle's attachment instructions and a persistent UUID mount. Verify its identity before any formatting. Make startup fail closed if the mount is absent.

```bash
uname -m
docker version
docker compose version
findmnt --mountpoint /srv/askmydocs || exit 1
sudo install -d -o 10001 -g 10001 -m 0750 /srv/askmydocs/data/pdf /srv/askmydocs/data/faiss
git clone https://github.com/HariNaik-bit/AskMyDocs.git
cd AskMyDocs
git checkout --detach 4ab6f2a
sudo docker build -t askmydocs:1.0.0rc1 backend
```

Fill a root-readable `/etc/askmydocs/backend.env` using [production configuration](production-configuration.md). Use the actual approved Vercel HTTPS URL in `CORS_ORIGINS`, the actual Funnel hostname and local probe names in `TRUSTED_HOSTS`, Secure cookies, and the verified TLS Neon database URL. Keep independent non-public credentials on the server. Set `RUN_MIGRATIONS` only for explicitly approved migration work. Before starting the worker:

```bash
sudo docker run --rm --env-file /etc/askmydocs/backend.env \
  --entrypoint python askmydocs:1.0.0rc1 -m alembic upgrade head
findmnt --mountpoint /srv/askmydocs || exit 1
sudo docker run -d --name askmydocs-backend \
  --memory 2g --cpus 2 --stop-timeout 100 \
  --env-file /etc/askmydocs/backend.env \
  --mount type=bind,src=/srv/askmydocs/data,dst=/data \
  -p 127.0.0.1:8000:8000 askmydocs:1.0.0rc1
curl --fail http://127.0.0.1:8000/ready
```

Prior to any restart or redeployment, verify the mount again. For unattended VM reboots use a service dependency on the data mount or equivalent fail-closed supervision before enabling public access. The initial command omits automatic restart so a reboot cannot start the container against an unmounted path.

After separate approval, use the [signed Tailscale Ubuntu repository](https://dl.tailscale.com/stable/) and a Personal plan. Sign in using `sudo tailscale up`; enable MagicDNS and HTTPS in that tailnet and restrict Funnel authorization to the designated operator/device. The following command publishes the approved backend only. Do not publish PostgreSQL, storage or admin endpoints through the tunnel. Use the resulting assigned hostname in the Vercel rewrite.

```bash
sudo tailscale funnel --bg --https=443 http://127.0.0.1:8000
sudo tailscale funnel status
```

```powershell
.\scripts\prepare-vercel.ps1 -BackendOrigin 'https://<approved-host>.<tailnet>.ts.net'
```

Deploy frontend separately only after approval. Use Vercel Hobby and its generated HTTPS hostname. The local rewrite generator was checked against a reserved example hostname. That check verifies the configuration shape only. Vercel's external rewrite timeout is 120 seconds, Funnel has bandwidth limits, and the deployed combination remains untested. Browser API calls stay relative to the Vercel origin. Verify the refresh cookie is host-only, Secure, HttpOnly, SameSite=Lax, scoped to `/api/auth`, and works on login, refresh, logout and reload. Test a synthetic PDF near the configured 10 MB limit, OCR and early SSE progress with the terminal event, authorized exports and downloads, denied cross-user access, and restart persistence. Leave API caching disabled. Keep the deployment gated if any test fails.

[Personal plan](https://tailscale.com/pricing) · [Funnel requirements](https://tailscale.com/docs/features/tailscale-funnel) · [Funnel CLI](https://tailscale.com/docs/reference/tailscale-cli/funnel) · [Vercel external rewrites](https://vercel.com/docs/routing/rewrites) · [Vercel limits](https://vercel.com/docs/limits)

## Verified release baseline

[GitHub](https://github.com/HariNaik-bit/AskMyDocs) uses public main. [Actions run 46144377777](https://github.com/HariNaik-bit/AskMyDocs/actions/runs/46144377777) passed on 4ab6f2a. Linux backend passed 78 tests at 90.83% coverage. Both amd64 and native Arm64 Docker builds passed PyMuPDF scanned PDF ingestion, Tesseract OCR, MiniLM embeddings, FAISS search, protected preview and restart checks. Native Arm64 sampled 448.6 MiB at warm search under a 2 GiB container limit. This is runner evidence, not a measurement of Oracle or Funnel.
