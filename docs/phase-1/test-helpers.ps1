# Helpers for MANUAL_TESTING_GUIDE.md. Load them with:  . .\docs\phase-1\test-helpers.ps1
# They talk only to the test copy on this computer (ports 8010 and 9010).
$Api = "http://127.0.0.1:8010/api/v1"
$Systems = "http://127.0.0.1:9010"

function Connect-Relay([string]$Email = "hr.ops@relay.test") {
    $reply = Invoke-RestMethod "$Api/auth/demo-login" -Method Post -ContentType application/json -Body (@{ email = $Email } | ConvertTo-Json)
    @{ Authorization = "Bearer $($reply.token)" }
}

# Every outside record for one person.  Show-Systems TBO1046
function Show-Systems([string]$Code) {
    $places = [ordered]@{ "Work account" = "directory/accounts"; "Laptop" = "assets/laptops"; "Access card" = "access/cards"; "Payroll" = "payroll/employees"; "Provident fund" = "statutory/pf" }
    foreach ($name in $places.Keys) {
        $found = @((Invoke-RestMethod "$Systems/$($places[$name])?employee_code=$Code").items)
        $status = if ($found.Count) { ($found | ForEach-Object { $_.status }) -join ", " } else { "nothing there" }
        [pscustomobject]@{ System = $name; Records = $found.Count; Status = $status }
    }
}

# Messages sent to a joiner or employee, newest last.  Show-Messages zoya@relay.test
function Show-Messages([string]$To) {
    (Invoke-RestMethod "$Systems/notify/messages").items | Where-Object { $_.recipient -like "*$To*" } | Select-Object channel, recipient, body | Format-List
}

# The new joiner or employee with this name, and their code.  Find-Person "Zoya"
function Find-Person([string]$Name) {
    (Invoke-RestMethod "$Api/employees" -Headers (Connect-Relay)) | Where-Object { $_.full_name -like "*$Name*" } | Select-Object full_name, employee_code, state, last_working_day
}

# A resignation dated yesterday, so nobody has to wait for 6 pm. Run it twice to test duplicates.
function Send-Resignation([string]$Code) {
    $person = (Invoke-RestMethod "$Api/employees" -Headers (Connect-Relay)) | Where-Object { $_.employee_code -eq $Code }
    if (-not $person) { Write-Warning "Nobody has the code $Code"; return }
    $day = (Get-Date).AddDays(-1).ToString("yyyy-MM-dd")
    $letter = @{ employee_code = $Code; resignation_date = $day; requested_last_day = $day; reason = "Moving city"; buyout_requested = $true; subject_label = $person.full_name }
    $body = @{ event = "employment.resignation.submitted"; subject_id = $Code; payload = $letter } | ConvertTo-Json -Depth 4
    $reply = Invoke-RestMethod "$Api/events" -Method Post -Headers (Connect-Relay) -ContentType application/json -Body $body
    if ($reply.existing.Count) { "Already being handled. No second exit was started." } else { "One exit started." }
    "See it at http://localhost:3000/runs/$($reply.run_ids[0])"
}

# Lose one outside record, to see whether Relay notices.  Remove-Record directory TBO1046
function Remove-Record([ValidateSet("directory", "assets", "access", "payroll")][string]$System, [string]$Code) {
    $path = @{ directory = "directory/accounts"; assets = "assets/laptops"; access = "access/cards"; payroll = "payroll/employees" }[$System]
    $found = @((Invoke-RestMethod "$Systems/$($path)?employee_code=$Code").items)
    if (-not $found.Count) { "There is no record to remove."; return }
    foreach ($record in $found) { Invoke-RestMethod "$Systems/_control/systems/$System/$($record.id)" -Method Delete | Out-Null }
    "Removed $($found.Count)."
}

# A probation review that is due now. The manager is asked at once.  Start-Probation TBO1019 "Meera Kulkarni"
function Start-Probation([string]$Code, [string]$Manager) {
    $hr = Connect-Relay
    $person = (Invoke-RestMethod "$Api/employees" -Headers $hr) | Where-Object { $_.employee_code -eq $Code }
    $boss = (Invoke-RestMethod "$Api/jobs/managers" -Headers $hr) | Where-Object { $_.name -like "$Manager*" } | Select-Object -First 1
    if (-not $person -or -not $boss) { Write-Warning "Check the code and the manager's name"; return }
    $payload = @{ employee_id = $person.id; probation_end = (Get-Date).AddDays(-1).ToString("yyyy-MM-dd"); manager_user_id = $boss.id; subject_label = $person.full_name }
    $body = @{ event = "employee.activated"; subject_id = $Code; payload = $payload } | ConvertTo-Json -Depth 4
    $reply = Invoke-RestMethod "$Api/events" -Method Post -Headers $hr -ContentType application/json -Body $body
    "See it at http://localhost:3000/runs/$($reply.run_ids[0]). $($boss.name) has the task."
}
