# Deployment readiness (local only, cloud not deployed)

The container specification is intended to work on a local Docker installation and managed containers such as Google Cloud Run or AWS ECS/Fargate. The app is read-only, has a bounded multipart body and /health, and the Dockerfile uses a non-root user and the runtime PORT. It never calls an LLM API from the HTTP interface. Docker itself was unavailable in the test environment, so the image build and runtime health check are not yet verified.

## Local container test

```bash
docker build -t data-quality-agent .
docker run --rm -p 127.0.0.1:8000:8080 --memory=512m --cpus=1 data-quality-agent
curl -f http://127.0.0.1:8000/health
```

Only repository source and the API dependency list enter the image. No input data, example credentials, secrets or test reports are copied into it.

## AWS ECS/Fargate + private ECR (design checklist)

1. Build, test, and scan the image locally before pushing to a private [ECR repository](https://docs.aws.amazon.com/AmazonECR/latest/userguide/ECR_on_ECS.html). Use an immutable tag or digest.
2. Define a small Fargate task with the private image, PORT=8080, a non-root container configuration, and the least privileged task execution role required to pull the image and write permitted logs. The application itself needs no cloud data or API permissions.
3. Use private subnets, no public task IP, restricted security groups and an authenticated private ingress if remote access is needed. See [AWS private ECS access design](https://docs.aws.amazon.com/prescriptive-guidance/latest/patterns/access-container-applications-privately-on-amazon-ecs-by-using-aws-fargate-aws-privatelink-and-a-network-load-balancer.html).
4. Add a task-definition container health check. ECS requires it in the task definition; the Dockerfile entry alone is not sufficient. An example health-check command for PORT=8080:

```json
{
  "command": ["CMD-SHELL", "python -c 'import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:8080/health\", timeout=3).close()'"],
  "interval": 30,
  "timeout": 5,
  "retries": 3,
  "startPeriod": 10
}
```

See [ECS health checks](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/healthcheck.html).

## Google Cloud Run + private Artifact Registry (design checklist)

1. Build, test and scan the image, then push under an immutable tag to a private registry in the intended region.
2. Create a Cloud Run service with that image. It listens on all container interfaces and honors the runtime PORT as required by the [Cloud Run container contract](https://docs.cloud.google.com/run/docs/container-contract).
3. Keep the service private and require authenticated invocations; do not grant access to everyone. Set internal ingress where appropriate and a narrow invoker policy with a minimally privileged service account. See [Cloud Run authentication](https://docs.cloud.google.com/run/docs/authenticating/overview).
4. Use startup/liveness checks against /health, one instance request at a time initially, short request timeouts, bounded instance count, and a low minimum instance count consistent with business requirements. For initial testing, use only the synthetic CSV and verify caller authentication plus the report output.

## Before real data or cloud costs

No cloud resource was created, no credential was installed, and no service was published. Cloud compute, registries, network resources and logs can generate charges even with no traffic. Require an approved budget and cleanup plan before deployment.

Do not upload business or personal data to a cloud service before confirming data residency, retention, encryption, ingress permissions and applicable company rules. Add perimeter rate limits and identity checks, review concurrency/memory limits under load, configure retention and avoid logging document data. This is a cloud-compatible design draft, not a production-ready or already deployed service.
