# Deploying to AWS (ECR + EKS)

This guide runs the email agent's poller 24/7 on Amazon EKS. The Docker image lives in Amazon ECR, and the settings from `.env` live in AWS Secrets Manager, synced into the cluster by [External Secrets Operator](https://external-secrets.io) (ESO).

```
your machine ──make push──► ECR ◄──pull── EKS node ── poller pod ──► Gmail / OpenAI / Postgres
                                                        ▲ env vars
Secrets Manager ──ESO (Pod Identity)──► Kubernetes Secret
```

Only the poller is deployed. There is no load balancer and no public URL, because the agent makes only outbound connections.

**Before you start:** get the agent working locally first (see the [README](../README.md)), including `docker compose up --build`. Local runs surface most problems with Gmail, the database or OpenAI faster than a cluster does.

## Costs

The cluster bills by the hour from the moment it exists. These are approximate on-demand prices; they vary by region.

| Item | ~ per month |
|---|---|
| EKS control plane ($0.10/hour) | $73 |
| 2 × t4g.small nodes | $25 |
| 2 × 20 GB node disks | $3 |
| 2 × public IPv4 addresses | $7 |
| Secrets Manager (1 secret) + ECR storage | $1 |
| **Total** | **~$110** |

There is no NAT gateway (it would add ~$35) and no load balancer. Delete everything with the steps under [Teardown](#teardown) when you're done.

## Prerequisites

- An AWS account and an IAM identity that can create EKS clusters, IAM roles, VPCs, ECR repositories and secrets. Administrator access is simplest.
- Installed: [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) (run `aws configure`), Docker with `buildx`, `kubectl`, [Helm](https://helm.sh/docs/intro/install/), `make`, `git`, and [eksctl](https://eksctl.io/installation/) if you take Path A in step 3.
- On macOS: `brew install awscli kubectl helm eksctl`.

Check what the Makefile will use. The region comes from `aws configure` and the account from your credentials:

```bash
make config
# override any value:  export AWS_REGION=eu-west-1
```

**CPU architecture:** the image is built for `linux/arm64`, to run on Graviton (`t4g`) nodes, which are cheaper. On Apple Silicon this builds natively. On an x86 machine, `buildx` emulates arm64; that is slower but works. To use x86 nodes instead, build with `make push PLATFORM=linux/amd64` and use a `t3.small` node type.

## 1. Push the image to ECR

```bash
make ecr     # creates the "email-agent" repository with scan-on-push (once)
make push    # builds and pushes <account>.dkr.ecr.<region>.amazonaws.com/email-agent:<git sha>
```

The tag is the current git commit. It gets a `-dirty` suffix if you have uncommitted changes, so commit first for a clean tag.

## 2. Store your settings in Secrets Manager

Create **one** secret named exactly `email-agent/prod`, in the same region as the cluster. Its keys are the variable names from [.env.example](../.env.example).

**Console (recommended, because the values never touch your shell history):** Secrets Manager → **Store a new secret** → **Other type of secret** → add one key/value row per variable:

| Key | Required |
|---|---|
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` | yes |
| `DATABASE_URL` | yes. Use the Supabase **session pooler** URL; the direct host is IPv6-only and the cluster is IPv4. |
| `OPENAI_API_KEY` | yes |
| `CLASSIFIER_MODEL`, `AGENT_MODEL`, `POLL_INTERVAL_SECONDS`, `COMPANY_NAME`, `COMPANY_DESCRIPTION`, `ALLOWED_SENDERS` (strongly recommended for demos), `PYDANTIC_AI_NO_BANNER` | optional |

Then: **Next** → secret name `email-agent/prod` → **Next** → leave rotation off → **Store**.

**CLI alternative:** put the JSON in a temporary file, then delete it:

```bash
aws secretsmanager create-secret --name email-agent/prod --secret-string file://secret.json
rm secret.json
```

If you named the secret differently, change `key:` in [deploy/k8s/external-secret.yaml](../deploy/k8s/external-secret.yaml) and the secret ARN in the IAM policy (step 3).

## 3. Create the EKS cluster

Choose one path.

### Path A: eksctl (one command, ~20 minutes)

```bash
make cluster
```

This renders [deploy/eksctl-cluster.yaml](../deploy/eksctl-cluster.yaml) with your region and account, then creates:
- a new VPC with public subnets in 2 availability zones and no NAT gateway
- the EKS cluster with the VPC CNI, CoreDNS, kube-proxy and **EKS Pod Identity Agent** add-ons
- a managed node group of 2 × `t4g.small` (Amazon Linux 2023, arm64) with 20 GB disks
- an IAM role `email-agent-eso` that can read only `email-agent/prod*`, linked to ESO's service account through Pod Identity
- cluster-admin access for the IAM identity that ran the command

eksctl updates your kubeconfig when it finishes. Skip to [step 4](#4-connect-kubectl).

### Path B: AWS Console

Use one region throughout.

**B1. VPC:** VPC console → **Create VPC** → **VPC and more**
- Name: `email-agent`
- Availability Zones: **2**, public subnets: **2**, private subnets: **0**
- NAT gateways: **None**, VPC endpoints: **None**
- After it's created, open each of the 2 subnets → **Actions** → **Edit subnet settings** → tick **Enable auto-assign public IPv4 address**. Nodes need public IPs to reach Gmail, OpenAI and your database, because there is no NAT gateway.

**B2. IAM roles:** IAM console → **Roles** → **Create role**
- `eksClusterRole`: trusted entity **AWS service → EKS → EKS - Cluster**; policy `AmazonEKSClusterPolicy`.
- `eksNodeRole`: trusted entity **AWS service → EC2**; policies `AmazonEKSWorkerNodePolicy`, `AmazonEC2ContainerRegistryReadOnly`, `AmazonEKS_CNI_Policy`.
- `email-agent-eso`: trusted entity **AWS service → EKS → EKS - Pod Identity**; no managed policies. After creating it, **Add permissions → Create inline policy → JSON**, replacing `REGION` and `ACCOUNT_ID`:
  ```json
  {
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Action": ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"],
      "Resource": "arn:aws:secretsmanager:REGION:ACCOUNT_ID:secret:email-agent/prod-*"
    }]
  }
  ```

**B3. Cluster:** EKS console → **Create cluster** → **Custom configuration**, with **EKS Auto Mode turned off**
- Name `email-agent`, cluster IAM role `eksClusterRole`, the default (latest) Kubernetes version
- Cluster authentication mode: **EKS API**. Keep "Allow cluster administrator access" on.
- Networking: VPC `email-agent`, both subnets. Endpoint access: **Public**.
- Add-ons: Amazon VPC CNI, CoreDNS, kube-proxy, **Amazon EKS Pod Identity Agent**
- Create it, then wait ~10–15 minutes until the status is **Active**.

**B4. Node group:** cluster → **Compute** → **Add node group**
- Name `default`, node IAM role `eksNodeRole`
- AMI type **Amazon Linux 2023 (ARM)**, instance type `t4g.small`, disk 20 GB
- Desired 2, minimum 1, maximum 2
- Subnets: both `email-agent` subnets

**B5. kubectl access for your CLI identity.** The identity you used in the Console may not be the one your AWS CLI uses. Run `aws sts get-caller-identity` to see the CLI's ARN. If it differs: cluster → **Access** → **Create access entry** → that ARN → access policy `AmazonEKSClusterAdminPolicy`, scope **Cluster**.

**B6. Pod Identity association:** cluster → **Access** → **Pod Identity associations** → **Create**
- IAM role `email-agent-eso`, namespace `external-secrets`, service account `external-secrets`

Do this **before** step 5. Pods only receive Pod Identity credentials when they start, so if you install ESO first, restart it afterwards with `kubectl -n external-secrets rollout restart deployment`.

## 4. Connect kubectl

```bash
make kubeconfig          # Path B only; eksctl already did this
kubectl get nodes        # 2 nodes, STATUS Ready
```

## 5. Install External Secrets Operator

```bash
make eso
kubectl -n external-secrets get pods   # 3 pods Running
```

## 6. Deploy the agent

> Stop any other poller on the same mailbox (local `uv run` or `docker compose`) first. Only one should run at a time.

```bash
make deploy
```

`make deploy` checks that the image tag exists in ECR, applies [deploy/k8s/](../deploy/k8s/) with your image and region filled in, and waits for the rollout. Run `make manifests` to see exactly what it applies.

## 7. Check it works

```bash
make status
```

- `clustersecretstore/aws-secrets`: `STATUS Valid`, `READY True`
- `externalsecret/email-agent-env`: `STATUS SecretSynced`
- `secret/email-agent-env` exists
- the `poller-…` pod is `Running` with 0 restarts

```bash
make logs     # expect "Polling every 60 seconds"
```

Then send a test email to the support mailbox from another address. Within one poll interval you should get a reply (or an acknowledgement, if it escalates), and the message should get the `ai-processed` label.

## Day-to-day

**Release a new version:** commit, then run

```bash
make push deploy
```

**Change a setting or rotate a credential:** edit the secret in Secrets Manager, then

```bash
kubectl -n email-agent annotate externalsecret email-agent-env force-sync=$(date +%s) --overwrite
kubectl -n email-agent rollout restart deployment/poller
```

(ESO also refreshes on its own every hour, but the pod only reads env vars at startup, so restart it either way.)

**Update the knowledge base:** edit `knowledge_base/` and run `uv run python -m scripts.seed_knowledge_base` from your machine. The agent reads the knowledge base from the database on every email, so no redeploy is needed.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Pod `ImagePullBackOff` | Wrong tag, or architecture mismatch (an arm64 image on x86 nodes, or the reverse). Check `kubectl -n email-agent describe pod`. The node role needs `AmazonEC2ContainerRegistryReadOnly`. |
| Pod `CreateContainerConfigError` | The Kubernetes Secret `email-agent-env` doesn't exist yet. Check the ExternalSecret. |
| ClusterSecretStore not `Valid` / ExternalSecret `SecretSyncedError` | ESO has no AWS credentials or permission. Check the Pod Identity association (namespace `external-secrets`, service account `external-secrets`), the secret's name and region, and the policy ARN. Restart ESO after fixing the association. `kubectl -n email-agent describe externalsecret email-agent-env` shows the error. |
| Pod `CrashLoopBackOff` | `make logs`. A missing required key in the secret shows up as a pydantic `ValidationError` at startup. |
| Database connection timeout | `DATABASE_URL` uses the IPv6-only direct host. Use the session pooler URL. |
| Gmail `invalid_grant` | The refresh token expired or was revoked. Tokens from an OAuth app in "Testing" status last 7 days; see the README. Generate a new token, update the secret, and force-sync. |
| `kubectl` says `Unauthorized` / `You must be logged in` | Your CLI identity has no access entry (Path B, step B5). |

## Teardown

Stopping the charges means deleting the cluster. The image and the secret cost almost nothing, but you can delete them too.

**Path A (eksctl):**

```bash
eksctl delete cluster --name email-agent --region "$AWS_REGION" --wait
```

This removes the nodes, the cluster, the VPC and the `email-agent-eso` role.

**Path B (Console),** in this order: delete the node group → delete the cluster → delete the `email-agent` VPC → delete the IAM roles `email-agent-eso`, `eksNodeRole` and `eksClusterRole`.

**Both paths:**

```bash
aws ecr delete-repository --repository-name email-agent --force
aws secretsmanager delete-secret --secret-id email-agent/prod --recovery-window-in-days 7
```
