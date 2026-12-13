// Phase 6 - SecureShip CI/CD pipeline
// Checkout -> Unit tests -> Security gates -> Build -> Image scan + SBOM -> Push
//   -> GitOps bump (Argo CD deploys to dev) -> Verify dev runs the new version
//
// CI  = build + test + scan every change.        CD = deliver: Argo CD applies Git to the cluster.
// Here Jenkins never touches the cluster (no kubeconfig in CI): it only changes Git (GitOps).
//
// Jenkins credentials required (Manage Jenkins > Credentials):
//   registry-creds   (Username/Password)  Docker Hub user + access token
//   gitops-token     (Username/Password)  GitHub user + fine-grained PAT (contents: write, this repo only)
// Optional global environment variables (Manage Jenkins > System > Global properties),
// so nothing environment-specific is hard-coded here:
//   SECURESHIP_REGISTRY, SECURESHIP_IMAGE_REPO, SECURESHIP_GITOPS_REPO, SECURESHIP_DEV_HOST
pipeline {
  agent any

  environment {
    // Every tool image is pinned to a version: an unpinned "latest" can change under you
    // (or be compromised) between two builds.
    PYTHON_IMAGE   = 'python:3.12-slim'
    GITLEAKS_IMAGE = 'zricethezav/gitleaks:v8.21.2'
    SEMGREP_IMAGE  = 'semgrep/semgrep:1.189.0'
    CHECKOV_IMAGE  = 'bridgecrew/checkov:3.4.15'
    TRIVY_IMAGE    = 'aquasec/trivy:0.58.1'
    // Trivy's vulnerability DB lives in a named volume so it downloads once, not every build
    TRIVY_CACHE = '-v trivy-cache:/root/.cache/trivy'
    // Tool containers run as a different user; tell Git the copied workspace is safe
    GIT_SAFE = '-e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=*'
  }

  options {
    timestamps()
    timeout(time: 60, unit: 'MINUTES')
    buildDiscarder(logRotator(numToKeepStr: '20'))
    disableConcurrentBuilds()
  }

  stages {
    stage('Checkout') {
      steps {
        checkout scm
        script {
          // Jenkins ignores "[skip ci]" by default, so without this check the pipeline's own
          // tag-bump commit would trigger a new build, which bumps again... forever.
          def msg = sh(script: 'git log -1 --pretty=%B', returnStdout: true)
          if (msg.contains('[skip ci]')) {
            currentBuild.result = 'NOT_BUILT'
            error('Commit made by CI ([skip ci]) - nothing to build.')
          }
          env.REGISTRY    = env.SECURESHIP_REGISTRY    ?: 'docker.io'
          env.IMAGE_REPO  = env.SECURESHIP_IMAGE_REPO  ?: 'alishaddad1256/secureship'
          env.GITOPS_REPO = env.SECURESHIP_GITOPS_REPO ?: 'github.com/alishaddad456/secureship.git'
          env.DEV_HOST    = env.SECURESHIP_DEV_HOST    ?: 'dev.secureship.local'
          // Computed here (not in environment{}) because the commit is only known after checkout.
          def sha = sh(script: 'git rev-parse --short HEAD', returnStdout: true).trim()
          env.IMAGE_TAG = "${env.BUILD_NUMBER}-${sha}"
          env.IMAGE     = "${env.IMAGE_REPO}:${env.IMAGE_TAG}"
          echo "Building ${env.IMAGE}"
        }
      }
    }

    stage('Unit tests') {
      steps {
        sh '''
          COPY_OUT="app/report.xml" ci/run-isolated.sh tests -w /src/app $PYTHON_IMAGE sh -c "
            pip install -q -r requirements-dev.txt &&
            pytest -q -p no:cacheprovider --junitxml=report.xml --cov=app --cov=db --cov-fail-under=80"
        '''
      }
      post { always { junit allowEmptyResults: true, testResults: 'app/report.xml' } }
    }

    // One tool per job - no two tools scan for the same thing:
    //   gitleaks = secrets · Semgrep = code (SAST) · Trivy = dependencies (SCA) · Checkov = config (IaC)
    stage('Security gates') {
      parallel {
        stage('Secrets - gitleaks') {
          steps {
            sh 'ci/run-isolated.sh gitleaks $GIT_SAFE $GITLEAKS_IMAGE detect --source /src --no-banner'
          }
        }
        stage('SAST - Semgrep') {
          steps {
            sh '''ci/run-isolated.sh semgrep $GIT_SAFE $SEMGREP_IMAGE semgrep scan \
                    --config p/python --config p/flask --config security/semgrep-rules.yml --error app/'''
          }
        }
        stage('SCA - Trivy fs') {
          steps {
            sh '''ci/run-isolated.sh trivyfs $TRIVY_CACHE $TRIVY_IMAGE fs --timeout 20m \
                    --scanners vuln --severity HIGH,CRITICAL --exit-code 1 /src'''
          }
        }
        stage('IaC - Checkov') {
          steps {
            sh 'ci/run-isolated.sh checkov $CHECKOV_IMAGE -d /src --config-file /src/security/.checkov.yaml'
          }
        }
      }
    }

    stage('Build image') {
      steps {
        sh 'docker build --pull --build-arg APP_VERSION=$IMAGE_TAG -t $IMAGE app/'
      }
    }

    stage('Scan image + SBOM - Trivy') {
      steps {
        // The image is exported to a tar file, so Trivy never gets the Docker socket
        // (the socket = root on the host).
        sh '''
          docker save "$IMAGE" -o image.tar
          ci/run-isolated.sh trivyimg $TRIVY_CACHE $TRIVY_IMAGE image --timeout 20m \
            --input /src/image.tar --severity CRITICAL --ignore-unfixed --exit-code 1
          COPY_OUT="sbom.cdx.json" ci/run-isolated.sh sbom $TRIVY_CACHE $TRIVY_IMAGE image --timeout 20m \
            --input /src/image.tar --format cyclonedx --output /src/sbom.cdx.json
        '''
        archiveArtifacts artifacts: 'sbom.cdx.json', allowEmptyArchive: true
      }
    }

    stage('Push image') {
      when { branch 'main' }
      steps {
        withCredentials([usernamePassword(credentialsId: 'registry-creds',
                         usernameVariable: 'REG_USER', passwordVariable: 'REG_PASS')]) {
          sh '''
            echo "$REG_PASS" | docker login "$REGISTRY" -u "$REG_USER" --password-stdin
            docker push "$IMAGE"
            docker logout "$REGISTRY"
          '''
        }
      }
    }

    stage('GitOps - bump image tag') {
      when { branch 'main' }
      steps {
        withCredentials([usernamePassword(credentialsId: 'gitops-token',
                         usernameVariable: 'GIT_USER', passwordVariable: 'GIT_TOKEN')]) {
          // The token is NEVER written into the URL or a command line (visible in `ps` and in
          // git error messages). Git asks a tiny helper script, which reads it from the env.
          sh '''
            set -eu
            sed -i "s|^  repository:.*|  repository: ${REGISTRY}/${IMAGE_REPO}|" helm/secureship/values-dev.yaml
            sed -i "s|^  tag:.*|  tag: \\"${IMAGE_TAG}\\"|" helm/secureship/values-dev.yaml
            git config user.email "jenkins@secureship.local"
            git config user.name  "Jenkins CI"
            git add helm/secureship/values-dev.yaml
            git commit -m "ci: deploy secureship ${IMAGE_TAG} to dev [skip ci]" || { echo "No change to deploy"; exit 0; }
            ASKPASS=$(mktemp)
            trap 'rm -f "$ASKPASS"' EXIT
            printf '%s\\n' '#!/bin/sh' 'case "$1" in Username*) printf "%s\\n" "$GIT_USER" ;; *) printf "%s\\n" "$GIT_TOKEN" ;; esac' > "$ASKPASS"
            chmod 700 "$ASKPASS"
            GIT_ASKPASS="$ASKPASS" GIT_TERMINAL_PROMPT=0 git -c credential.helper= push "https://${GITOPS_REPO}" HEAD:main
          '''
        }
      }
    }

    stage('Verify dev deployment') {
      when { branch 'main' }
      steps {
        // Argo CD syncs Git to the cluster (polls every ~3 min). /readyz reports the running
        // image tag and also checks the database, so "version matches" = deployed AND healthy.
        sh '''
          for i in $(seq 1 40); do
            v=$(curl -fsS -m 5 -H "Host: ${DEV_HOST}" http://host.docker.internal/readyz 2>/dev/null \
                | grep -o '"version":"[^"]*"' | cut -d'"' -f4 || true)
            if [ "$v" = "$IMAGE_TAG" ]; then echo "dev is running ${IMAGE_TAG} and is ready"; exit 0; fi
            echo "waiting for Argo CD (dev reports: ${v:-unreachable})..."; sleep 15
          done
          echo "dev did not reach ${IMAGE_TAG} within 10 minutes - check Argo CD"; exit 1
        '''
      }
    }
  }

  post {
    always  { sh 'rm -f image.tar; [ -n "${IMAGE:-}" ] && docker image rm "$IMAGE" || true' }
    success { echo "Released ${env.IMAGE} - running in dev." }
    failure { echo 'Pipeline failed - check the stage output above.' }
  }
}
