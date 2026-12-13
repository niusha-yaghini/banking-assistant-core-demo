# Run from the extracted project root. Only the exact reviewed paths are removed.
param([switch]$Apply)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (!(Test-Path -LiteralPath (Join-Path $root 'app/v3/bootstrap.py')) -or !(Test-Path -LiteralPath (Join-Path $root 'scripts/run.py'))) { throw 'Extract the patch into the project root first.' }
$paths = @(
    'app/v2'
    'static/v2.js'
    'static/v2.css'
    'static/v2.html'
    'static/v2-inspector.js'
    'static/app'
    'static/docs'
    'static/static'
    'static/tests'
    'tests/test_browser.py'
    'docs/architecture/NIUSHA_ARCHITECTURE_V2.md'
    'tests/test_v2_ollama_provider.py'
    'tests/test_v2_balance_disclosure.py'
    'tests/test_v2_persian_text.py'
    'tests/test_v2_tool_registry.py'
    'tests/test_v2_playground.py'
    'tests/test_v2_state_revision.py'
    'tests/test_v2_contracts.py'
    'tests/test_v2_balance_browser.py'
    'tests/test_v2_dependency_state.py'
    'tests/test_v2_workflows.py'
    'tests/test_v2_mixed_intents.py'
    'tests/test_v2_banking_simulator.py'
    'tests/test_v2_destination_registration.py'
    'tests/test_v2_method_funding_revision.py'
    'tests/test_v2_canonical_parameters.py'
    'tests/test_v2_cross_task_funding.py'
    'tests/test_v2_runtime.py'
    'docs/state-redesign-phase1.md'
    'docs/state-redesign-phase3.md'
    'docs/V2.5_OLLAMA_WIRE_EXAMPLES.md'
    'docs/V2_DEVELOPMENT_HISTORY.md'
    'docs/state-redesign-phase2.md'
)
foreach ($relative in $paths) {
    $target = Join-Path $root $relative
    if (Test-Path -LiteralPath $target) {
        if ($Apply) { Remove-Item -LiteralPath $target -Recurse -Force; Write-Host "Removed $relative" }
        else { Write-Host "Would remove $relative" }
    }
}
if (!$Apply) { Write-Host 'Preview only. Run again with -Apply to delete.' }
