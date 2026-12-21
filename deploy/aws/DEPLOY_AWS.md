# Deploying tankfound on AWS

The app is a static website: the Python calculation engine runs inside each user's browser
(WebAssembly), so AWS only stores and serves files. No server, database or API key is needed.

| | |
|---|---|
| What runs on AWS | S3 (files) + CloudFront (HTTPS delivery), or Amplify Hosting |
| Typical cost | a few US$ per month for a team (storage ~35 MB; traffic ~10 MB per first visit, cached after) |
| Region assumed | `ap-south-1` (Mumbai); change it in any step below |
| Saved revisions | kept in each user's browser; share designs with **Save file** / **Open file** (.json) |
| Not available in this version | AI document import (needs the server stack; see the end) |

Choose **one** of the ways below. **Option G (Git)** is recommended: connect once, then every push deploys.

## Option G: Amplify Hosting connected to GitHub (recommended)

The repo already contains `amplify.yml` (build settings) and `frontend/customHttp.yml` (security headers).

1. AWS console → region **Asia Pacific (Mumbai)** → **AWS Amplify** → **Create new app**.
2. Choose **GitHub** → **Next**. GitHub asks you to authorise *AWS Amplify*; allow it access to
   the repository `Ddharsh1707/tankfound` only.
3. Repository `Ddharsh1707/tankfound`, branch `main`. Tick **My app is a monorepo** and enter `frontend`
   as the root directory → **Next**.
4. Amplify reads `amplify.yml` from the repo; leave the build settings as shown.
   (No environment variables or service role are needed.) → **Next** → **Save and deploy**.
5. The first build takes about 5–8 minutes (installs Node 22 and Python 3.11, packages the engine).
   When it shows *Deployed*, open the `https://main.xxxxx.amplifyapp.com` link.

From then on, every push to `main` rebuilds and redeploys automatically. To deploy only after the
engineering tests pass, turn off auto-build and use the **deploy-aws** GitHub workflow instead (Option C),
or keep auto-build and rely on branch protection so only tested commits reach `main`.

If the build log shows a Python install error, open **Hosting → Build settings → Build image settings**
and choose the **Amazon Linux 2023** image, then redeploy.

## Option A: Amplify Hosting, upload a zip (simplest, no tools)

1. Download `tankfound-site.zip` (attached to the chat, or build it: `cd frontend && npm ci && npm run build:hosted`,
   then zip the *contents* of `frontend/hosted/dist`, so `index.html` is at the top of the zip).
2. AWS console → region **Asia Pacific (Mumbai)** → **AWS Amplify** → **Create new app** → **Deploy without Git**.
3. App name `tankfound`, branch `main`, choose **Drag and drop**, drop the zip, **Save and deploy**.
4. When it shows *Deployed*, open the `https://main.xxxxx.amplifyapp.com` link.
5. To update later: open the app in Amplify → **Deploy updates** → drop the new zip.

## Option B: S3 + CloudFront from your computer (one command)

Needs the AWS CLI v2 signed in to your account (`aws configure` or `aws sso login`), Node 22 and Python 3.12+.

```bash
git clone https://github.com/Ddharsh1707/tankfound && cd tankfound
deploy/aws/deploy.sh ap-south-1 tankfound-site
```

It builds the site, creates the CloudFormation stack `tankfound-site` from `deploy/aws/site.yaml`
(a private, encrypted S3 bucket reachable only through CloudFront, HTTPS only, security headers),
uploads the files and prints the address. The first CloudFront deployment takes 5–10 minutes.
Run the same command again to deploy a new version.

## Option C: automatic deploys from GitHub (after Option B)

Every push to `main` that passes the engineering tests is deployed, with short-lived credentials
(no AWS keys stored in GitHub).

1. Do Option B once (it creates the `tankfound-site` stack).
2. AWS console → **CloudFormation** → **Create stack** → upload `deploy/aws/github-oidc.yaml`.
   Keep the defaults (set `CreateOidcProvider` to `false` if your account already has the GitHub provider).
   Tick the IAM acknowledgement → **Create**. Copy the output **DeployRoleArn**.
3. GitHub → repository **Settings** → **Secrets and variables** → **Actions** → **Variables** tab:
   - `AWS_DEPLOY_ROLE_ARN` = the role ARN from step 2
   - `AWS_REGION` = `ap-south-1` (optional; this is the default)
4. Push to `main`, or run the **deploy-aws** workflow by hand from the **Actions** tab.

The role can only upload to the site bucket and refresh its CloudFront distribution.

## Custom domain (optional)

Amplify: **Hosting → Custom domains → Add domain** and follow the DNS steps.
CloudFront: request a certificate in ACM in **us-east-1**, add the domain as an alternate domain
name on the distribution, then point a CNAME (or Route 53 alias) at the CloudFront address.

## Later: full server stack

If you need AI document import or shared revisions on the server, the repo also contains
`backend/Dockerfile` (engine API for AWS App Runner / ECS) and the Next.js web app in `frontend/`
(`npm run build`); see the main README. That stack costs roughly US$30–60 per month.
