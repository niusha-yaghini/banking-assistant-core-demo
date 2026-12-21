#Requires -RunAsAdministrator
# One-time opt-in for the private demo on the company Ethernet subnet.
$ErrorActionPreference = 'Stop'
$override = Join-Path $PSScriptRoot '..\compose.override.yaml'
if (Test-Path -LiteralPath $override) {
    throw 'compose.override.yaml already exists. Review it before enabling LAN.'
}
$address = Get-NetIPAddress -IPAddress '192.168.250.56' -AddressFamily IPv4
if ($address.PrefixLength -ne 24) { throw 'Expected 192.168.250.56/24.' }
$category = (Get-NetConnectionProfile -InterfaceIndex $address.InterfaceIndex).NetworkCategory
$profile = if ($category -eq 'DomainAuthenticated') { 'Domain' } else { [string]$category }
$firewall = Get-NetFirewallProfile -PolicyStore ActiveStore -Name $profile
if ($firewall.Enabled -ne 'True' -or $firewall.AllowLocalFirewallRules -eq 'False' -or
    (Get-Service MpsSvc).Status -ne 'Running') {
    throw "Contact IT to enable the $profile firewall and local rules before publishing V3."
}

# An explicit block takes priority over any wider Docker allow rule.
$common = @{
    Direction = 'Inbound'
    Protocol = 'TCP'
    LocalAddress = '192.168.250.56'
    LocalPort = 8000
    Profile = 'Any'
    Enabled = 'True'
}
$block = 'Niusha-V3-Block-Outside-LAN'
$allow = 'Niusha-V3-Allow-LAN'
New-NetFirewallRule @common -Name $block -DisplayName $block -Action Block -RemoteAddress @(
    '0.0.0.1-192.168.249.255', '192.168.251.0-255.255.255.254'
) | Out-Null
New-NetFirewallRule @common -Name $allow -DisplayName $allow -Action Allow -RemoteAddress '192.168.250.0/24' | Out-Null
foreach ($name in @($block, $allow)) {
    $rule = Get-NetFirewallRule -PolicyStore ActiveStore -Name $name
    if ($rule.Enabled -ne 'True' -or $rule.PrimaryStatus -ne 'OK') {
        throw "Firewall rule $name is inactive. LAN publishing remains disabled."
    }
}
@'
services:
  app:
    ports: !override
      - "192.168.250.56:8000:8000"
    environment:
      DESKTOP_BIND: "192.168.250.56"
      DESKTOP_NETWORK: "192.168.250.0/24"
      NIUSHA_V3_ALLOW_LAN: "true"
'@ | Out-File -LiteralPath $override -Encoding ascii -NoClobber
Write-Output 'LAN configured. Run docker compose up -d --build from the repository.'
