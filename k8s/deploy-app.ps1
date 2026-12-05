# Сервіси застосунку та gateway: збирання образів і розгортання.
# Спочатку має бути виконано deploy-base.ps1. Повторний запуск оновлює код.

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$namespace = "proactive-ed"
$services = "auth", "planning", "progress", "analytics"

function Invoke-Kube {
    & kubectl --context docker-desktop --namespace $namespace @args
    if ($LASTEXITCODE -ne 0) { throw "Команда kubectl завершилася з помилкою: $args" }
}

foreach ($service in $services) {
    & docker build --tag "proactive-ed/${service}:k8s" (Join-Path $root "services\$service")
    if ($LASTEXITCODE -ne 0) { throw "Не вдалося зібрати образ $service" }
}

Invoke-Kube delete configmap gateway-config --ignore-not-found
Invoke-Kube create configmap gateway-config "--from-file=$(Join-Path $PSScriptRoot 'nginx.conf')"

Invoke-Kube apply -f (Join-Path $PSScriptRoot "30-services.yaml")
Invoke-Kube apply -f (Join-Path $PSScriptRoot "40-gateway.yaml")

# Тег образу не змінюється, тому для нового коду поди треба перезапустити
$deployments = $services + "gateway"
foreach ($name in $deployments) { Invoke-Kube rollout restart "deployment/$name" }
foreach ($name in $deployments) { Invoke-Kube rollout status "deployment/$name" --timeout=180s }

Invoke-Kube get "pods,services"
