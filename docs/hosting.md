# Backend hosting options

Reviewed November 28, 2026. Start validation with one worker, 2 vCPUs, 2 GiB RAM and a durable volume. The 584 MiB warm Windows working set excludes the OCR child and PostgreSQL. Linux minimum requirements remain unmeasured.

| Provider | Resource and cost fit | Constraints |
| --- | --- | --- |
| Railway Hobby | $5 monthly minimum, with CPU, memory, volume and network metered. For example, 0.6 GB average RAM and 0.1 vCPU average use plus 5 GB volume estimates $8.75/month before egress. Actual usage can be higher. | Docker, managed TLS and volumes. Free offers up to 0.5 GB RAM and 1 vCPU. Public HTTP permits up to 15 minutes with data transfer and has a five-minute inactivity limit. |
| Fly.io | Example regional rate $11.39/month for a continuously running 2-shared-vCPU, 2 GB VM. A 5 GB volume at $0.15/GB is another $0.75 before network and snapshots. | Docker, TLS and host-local volumes. Shared CPU, regional rates and cold starts need measurement. Trial caps are temporary, including two total VM hours. Validate streaming and OCR against proxy and idle settings. |
| Render | 1 CPU and 2 GB at $25/month, or 2 CPU and 4 GB at $85/month. A 5 GB persistent disk adds $1.25/month. | Free web services have 512 MB RAM, no persistent disk, and idle spin-down. Paid services support Docker, TLS, attached disks and long web requests. A disk limits the service to a single instance and affects deploy availability. |
| OCI Always Free A1 VM | Conditional $0 option. Allocate within the published Always Free Arm allowance of 1,500 OCPU-hours and 9,000 GB-hours/month. | Verify tenancy capacity, the eligible volume allocation and Arm wheels for all pinned Python packages first. You manage TLS, OS updates, firewall, process restarts and backups. Idle instance reclamation limits demo reliability. |

Provider sources. [Railway plans and rates](https://docs.railway.com/pricing/plans) · [Railway networking](https://docs.railway.com/networking/public-networking/specs-and-limits) · [Fly regional pricing](https://fly.io/docs/about/pricing/) · [Fly trials](https://fly.io/docs/about/free-trial/) · [Render compute](https://render.com/docs/compute-plans) · [Render plans and disk pricing](https://render.com/pricing) · [Render idle limits](https://render.com/docs/free) · [Render persistent disks](https://render.com/docs/disks) · [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

**Recommendation.** Railway Hobby is the lowest-friction paid option if metered spend is acceptable. Fly.io is another option for a single persistent worker with a clearer always-on VM estimate. OCI is a free candidate subject to capacity and image verification. No managed free tier in this comparison is verified for this workload. The zero-cloud-cost fallback is the local Windows app or the isolated Compose profile.

The estimates apply to backend compute and the specified example volume. Neon has a free PostgreSQL allowance and scales to zero. Frontend proxy transfer, Gemini usage, network charges, backups and any database overage remain separate. [Neon pricing](https://neon.com/pricing) · [Vercel proxy limits](https://vercel.com/docs/limits)

## Zero-cost shortlist

Oracle A1 Flex is the first cloud candidate for the complete application. Oracle documents 1,500 OCPU-hours and 9,000 GB-hours per month, equivalent to 2 OCPUs and 12 GB of RAM, plus 200 GB of combined boot/block storage and five volume backups in the home region. A first rehearsal could use 2 OCPUs, 4 GB RAM, a 50 GB boot disk and a separate 50 GB persistent data volume. Region capacity and idle reclamation apply. Account verification typically requires a card even on the free tier. This evaluation did not create an account or activate billing.

Docker Engine supports Ubuntu Arm64. PyTorch publishes a CPython 3.12 Arm64 CPU wheel for the exact 2.15.0 pin. The Arm64 Compose CI check exercises the actual dependency set, MiniLM, Tesseract, FAISS and volume persistence. GitHub Actions runs that test on a native Linux Arm runner. OCI provisioning, memory and storage remain to be verified separately.

Hugging Face lists 2 vCPUs and 16 GB for CPU Basic but requires a paid plan to create a Docker compute Space. Its default disk is ephemeral. Google Compute Engine offers e2-micro and 30 GB persistent disk in eligible US regions, but Google Free Tier requires a billing account and e2-micro falls below the 2 GiB validation target. Render and Railway free services are below the measured warm memory requirement. A local Linux installation remains the fallback if Oracle verification or capacity is unavailable.

[OCI resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) · [OCI signup](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm) · [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [PyTorch CPU wheels](https://download.pytorch.org/whl/cpu/torch/) · [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview) · [Google Free Tier](https://docs.cloud.google.com/free/docs/free-cloud-features)
