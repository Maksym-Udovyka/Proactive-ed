# Перенесення бази з Docker Compose у Kubernetes.
# База кластера ЗАМІНЮЄТЬСЯ копією бази Compose. База Compose не змінюється.
# Сервіси застосунку в Compose після скрипту залишаються зупиненими.

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$namespace = "proactive-ed"
$services = "auth", "planning", "progress", "analytics"
$psqlCount = 'psql -U $POSTGRES_USER -d $POSTGRES_DB -v ON_ERROR_STOP=1 -tA -f /tmp/count-rows.sql'

function Invoke-Kube {
    & kubectl --context docker-desktop --namespace $namespace @args
    if ($LASTEXITCODE -ne 0) { throw "Команда kubectl завершилася з помилкою: $args" }
}

function Invoke-Compose {
    & docker compose --profile tunnel @args
    if ($LASTEXITCODE -ne 0) { throw "Команда docker compose завершилася з помилкою: $args" }
}

Write-Host "Дані в базі Kubernetes буде замінено даними з Docker Compose."
if ((Read-Host "Введіть yes, щоб продовжити") -ne "yes") { Write-Host "Скасовано."; return }

Push-Location $root
try {
    $pod = Invoke-Kube get pod -l app=postgres -o 'jsonpath={.items[0].metadata.name}'

    # Спершу закриваємо вхід, потім даємо подіям дійти до progress
    Invoke-Compose up -d postgres rabbitmq planning progress
    Invoke-Compose stop ngrok gateway
    Write-Host "Очікування обробки подій..."
    Start-Sleep -Seconds 45

    Invoke-Compose cp k8s/count-rows.sql postgres:/tmp/count-rows.sql
    $before = Invoke-Compose exec -T postgres sh -c $psqlCount
    if ($before -notcontains "unpublished|0") { throw "У planning.outbox є невідправлені події. Перевірте planning і rabbitmq." }

    $queues = Invoke-Compose exec -T rabbitmq rabbitmqctl -q list_queues name messages
    $waiting = $queues | Where-Object { $_ -match '^progress\.planning-events\s+[1-9]' }
    if ($waiting) { throw "У черзі progress.planning-events є необроблені повідомлення. Перевірте progress." }

    Invoke-Compose stop auth planning progress analytics
    $before = Invoke-Compose exec -T postgres sh -c $psqlCount

    # Дамп містить дані користувачів, тому зберігається поза репозиторієм
    $folder = Join-Path $env:TEMP ("proactive-ed-dump-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    New-Item -ItemType Directory -Path $folder | Out-Null
    $dump = Join-Path $folder "proactive_ed.dump"
    Invoke-Compose exec -T postgres sh -c 'pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc -f /tmp/proactive_ed.dump'
    Invoke-Compose cp postgres:/tmp/proactive_ed.dump $dump

    try {
        foreach ($service in $services) { Invoke-Kube scale "deployment/$service" --replicas=0 }
        Invoke-Kube wait --for=delete pod -l "app in (auth,planning,progress,analytics)" --timeout=120s

        # kubectl cp сприймає двокрапку в "C:\..." як ім'я пода, тому шлях відносний
        Push-Location $folder
        try { Invoke-Kube cp proactive_ed.dump "${pod}:/tmp/proactive_ed.dump" }
        finally { Pop-Location }
        Invoke-Kube cp k8s/count-rows.sql "${pod}:/tmp/count-rows.sql"

        # Однією транзакцією: у разі помилки база кластера лишається як була
        # тут kubectl напряму: функції PowerShell можуть загубити роздільник "--"
        & kubectl --context docker-desktop -n $namespace exec $pod -- sh -c 'pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --clean --if-exists --no-owner --single-transaction --exit-on-error /tmp/proactive_ed.dump'
        if ($LASTEXITCODE -ne 0) { throw "Не вдалося відновити базу в кластері" }
        $after = & kubectl --context docker-desktop -n $namespace exec $pod -- sh -c $psqlCount
        if ($LASTEXITCODE -ne 0) { throw "Не вдалося порахувати рядки в кластері" }
    }
    finally {
        foreach ($service in $services) { Invoke-Kube scale "deployment/$service" --replicas=1 }
    }
    foreach ($service in $services) { Invoke-Kube rollout status "deployment/$service" --timeout=180s }

    Write-Host "`nРядків у базі Compose:"
    $before | Write-Host
    $difference = Compare-Object $before $after
    if ($difference) {
        Write-Host "`nРядків у базі Kubernetes:"
        $after | Write-Host
        throw "Кількість рядків не збігається."
    }
    Write-Host "`nГотово: кількість рядків у базах збігається."
    Write-Host "Копія бази: $dump (містить дані користувачів, видаліть, коли не буде потрібна)."
}
finally {
    Pop-Location
}
