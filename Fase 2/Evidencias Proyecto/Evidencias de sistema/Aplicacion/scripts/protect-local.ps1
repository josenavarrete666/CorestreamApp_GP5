param([switch]$Check)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$directories = @((Join-Path $backend '.local'), (Join-Path $root '.local'))
if (-not (Test-Path -LiteralPath $backend -PathType Container)) {
    throw 'The backend directory is missing.'
}
$current = [Security.Principal.WindowsIdentity]::GetCurrent().User
$allowed = @($current.Value, 'S-1-5-18', 'S-1-5-32-544')
foreach ($directory in $directories) {
    if (-not (Test-Path -LiteralPath $directory -PathType Container)) {
        if ($Check -and $directory -eq (Join-Path $root '.local')) { continue }
        if ($Check) { throw 'The local directory is missing.' }
        [void][IO.Directory]::CreateDirectory($directory)
    }
    if (-not $Check) {
        # Only a DACL: avoid requesting SeSecurityPrivilege for SACL/owner state.
        $acl = New-Object Security.AccessControl.DirectorySecurity
        $acl.SetAccessRuleProtection($true, $false)
        foreach ($sid in $allowed) {
            $identity = New-Object Security.Principal.SecurityIdentifier($sid)
            $rule = New-Object Security.AccessControl.FileSystemAccessRule(
                $identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
            $acl.AddAccessRule($rule)
        }
        [IO.Directory]::SetAccessControl($directory, $acl)
    }
    $acl = Get-Acl -LiteralPath $directory
    if (-not $acl.AreAccessRulesProtected) { throw 'Local permissions still inherit from the project.' }
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    if ($rules.Count -ne $allowed.Count) { throw 'Unexpected local access rules.' }
    foreach ($rule in $rules) {
        if ($rule.IdentityReference.Value -notin $allowed -or
            $rule.AccessControlType -ne 'Allow' -or
            $rule.FileSystemRights -ne 'FullControl' -or
            $rule.InheritanceFlags -ne 'ContainerInherit,ObjectInherit') {
            throw 'Unexpected local access rule.'
        }
    }
}
'Local Windows permissions verified: current user, SYSTEM and Administrators.'
