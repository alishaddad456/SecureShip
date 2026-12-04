// Phase 6 - SecureShip CI/CD pipeline
// Build -> Test -> Security gates -> Image -> Scan -> Push -> GitOps bump (Argo CD deploys)
//
// Jenkins credentials required:
//   registry-creds   (Username/Password)  Docker Hub user + access token
//   gitops-token     (Username/Password)  GitHub user + PAT with repo write access
pipeline {
  agent any

  environment {
    REGISTRY   = 'docker.io'
    IMAGE_REPO = 'alishaddad1256/secureship'
    GITOPS_REPO = 'github.com/alishaddad456/secureship.git'
    TRIVY_VERSION = '0.58.1'
    // Keep Trivy's vulnerability DB in a named volume so it downloads once, not every build
    TRIVY_CACHE = '-v trivy-cache:/root/.cache/trivy'
    // Jenkins runs in Docker and its workspace is a named volume, so tool containers
    // share it with --volumes-from instead of -v $PWD (which would mount an empty dir).
    VOLS = '--volumes-from jenkins'
    // Tool containers run as a different user than Jenkins; tell Git the workspace is safe
    // (otherwise gitleaks/semgrep fail with "detected dubious ownership").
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
          docker run --rm $VOLS -w "$WORKSPACE/app" python:3.12-slim sh -c "
            pip install -q -r requirements-dev.txt &&
            pytest -q --junitxml=report.xml --cov=app --cov-fail-under=80"
        '''
      }
      post { always { junit allowEmptyResults: true, testResults: 'app/report.xml' } }
    }

    stage('Security gates') {
      parallel {
        stage('Secrets - gitleaks') {
          steps {
            sh 'docker run --rm $VOLS $GIT_SAFE zricethezav/gitleaks:v8.21.2 detect --source "$WORKSPACE" --no-banner'
          }
        }
        stage('SAST - Semgrep') {
          steps {
            sh '''docker run --rm $VOLS $GIT_SAFE -w "$WORKSPACE" semgrep/semgrep semgrep scan \
                    --config p/python --config p/flask --config security/semgrep-rules.yml --error app/'''
          }
        }
        stage('SCA - Trivy fs') {
          steps {
            sh '''docker run --rm $VOLS $TRIVY_CACHE aquasec/trivy:$TRIVY_VERSION fs --timeout 20m \
                    --scanners vuln,secret --severity HIGH,CRITICAL --exit-code 1 "$WORKSPACE"'''
          }
        }
        stage('IaC - Checkov') {
          steps {
            sh '''docker run --rm $VOLS -w "$WORKSPACE" bridgecrew/checkov \
                    -d . --config-file security/.checkov.yaml'''
          }
        }
      }
    }

    stage('Build image') {
      steps {
        sh 'docker build --pull --build-arg APP_VERSION=$IMAGE_TAG -t $IMAGE app/'
      }
    }

    stage('Scan image - Trivy') {
      steps {
        sh '''
          docker run --rm -v /var/run/docker.sock:/var/run/docker.sock $TRIVY_CACHE aquasec/trivy:$TRIVY_VERSION image --timeout 20m \
            --severity CRITICAL --ignore-unfixed --exit-code 1 $IMAGE
          docker run --rm -v /var/run/docker.sock:/var/run/docker.sock $VOLS $TRIVY_CACHE aquasec/trivy:$TRIVY_VERSION image --timeout 20m \
            --format cyclonedx --output "$WORKSPACE/sbom.cdx.json" $IMAGE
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
            echo "$REG_PASS" | docker login $REGISTRY -u "$REG_USER" --password-stdin
            docker push $IMAGE
            docker logout $REGISTRY
          '''
        }
      }
    }

    stage('GitOps - bump image tag') {
      when { branch 'main' }
      steps {
        withCredentials([usernamePassword(credentialsId: 'gitops-token',
                         usernameVariable: 'GIT_USER', passwordVariable: 'GIT_TOKEN')]) {
          sh '''
            sed -i "s|^  repository:.*|  repository: ${REGISTRY}/${IMAGE_REPO}|" helm/secureship/values-dev.yaml
            sed -i "s|^  tag:.*|  tag: \\"${IMAGE_TAG}\\"|" helm/secureship/values-dev.yaml
            git config user.email "jenkins@secureship.local"
            git config user.name  "Jenkins CI"
            git add helm/secureship/values-dev.yaml
            git commit -m "ci: deploy secureship ${IMAGE_TAG} to dev [skip ci]" || exit 0
            git push https://${GIT_USER}:${GIT_TOKEN}@${GITOPS_REPO} HEAD:main
          '''
        }
      }
    }
  }

  post {
    always  { sh '[ -n "$IMAGE" ] && docker image rm "$IMAGE" || true' }
    success { echo "Released ${IMAGE} - Argo CD will sync it to dev." }
    failure { echo 'Pipeline failed - check the security gate output above.' }
  }
}
