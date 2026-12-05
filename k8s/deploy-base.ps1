# Основа в Kubernetes: ConfigMap із SQL, PostgreSQL і RabbitMQ.
# Перед запуском мають існувати namespace і Secret proactive-ed-secrets.
# Повторний запуск безпечний: дані на дисках не змінюються.

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$namespace = "proactive-ed"

# Завжди кластер Docker Desktop, навіть якщо в kubectl обрано інший
function Invoke-Kube {
    & kubectl --context docker-desktop --namespace $namespace @args
    if ($LASTEXITCODE -ne 0) { throw "Команда kubectl завершилася з помилкою: $args" }
}

# ConfigMap створюється заново, щоб у ньому були актуальні файли
function Set-ConfigMap($name, $path) {
    Invoke-Kube delete configmap $name --ignore-not-found
    Invoke-Kube create configmap $name "--from-file=$(Join-Path $root $path)"
}

Invoke-Kube apply -f (Join-Path $PSScriptRoot "00-namespace.yaml")
Invoke-Kube get secret proactive-ed-secrets -o name

Set-ConfigMap "postgres-init" "db\init\00-init.sh"
foreach ($service in "auth", "planning", "progress", "analytics") {
    Set-ConfigMap "sql-$service" "services\$service\sql\1.0.0"
}

Invoke-Kube apply -f (Join-Path $PSScriptRoot "10-postgres.yaml")
Invoke-Kube apply -f (Join-Path $PSScriptRoot "20-rabbitmq.yaml")

Invoke-Kube rollout status deployment/postgres --timeout=300s
Invoke-Kube rollout status deployment/rabbitmq --timeout=300s
Invoke-Kube get "pods,services,persistentvolumeclaims"
