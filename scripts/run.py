"""Run Niusha V3 on Windows with psycopg-compatible selector event loop.
Normal MOCK banking launches require workflow-first. Use --legacy-agent only
for explicit A/B comparison, or --check-config for a non-network preflight.
"""
import argparse
import asyncio
import os
from pathlib import Path
import uvicorn
from dotenv import dotenv_values
from app.v3.infrastructure.settings import V3Settings


def launch_settings(file_values, process_values, *, legacy_agent=False):
    """Use the same environment precedence as app.main; expose no secrets."""
    environment={**file_values, **process_values}
    overrides={}
    enabled=str(environment.get('NIUSHA_V3_ENABLED','true')).strip().lower()=='true'
    banking=str(environment.get('NIUSHA_V3_MOCK_BANKING_ENABLED','false')).strip().lower()=='true'
    if enabled and banking:
        if legacy_agent:
            overrides['NIUSHA_V3_WORKFLOW_FIRST_ENABLED']='false'
        else:
            if 'NIUSHA_V3_TOOL_CATALOG_MODE' not in environment:
                overrides['NIUSHA_V3_TOOL_CATALOG_MODE']='hybrid'
            if str(environment.get('NIUSHA_V3_WORKFLOW_FIRST_ENABLED','true')).strip().lower()=='false':
                source='process environment' if 'NIUSHA_V3_WORKFLOW_FIRST_ENABLED' in process_values else '.env'
                raise ValueError(f'Workflow-first explicitly disabled in {source}. Set NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true or use --legacy-agent for deliberate A/B comparison.')
            if environment.get('NIUSHA_V3_TOOL_CATALOG_MODE','hybrid')!='hybrid':
                raise ValueError('Workflow-first requires NIUSHA_V3_TOOL_CATALOG_MODE=hybrid. Use --legacy-agent for deliberate A/B comparison.')
    # Validation errors may contain secrets; never include their raw text.
    try:
        settings=V3Settings.from_environment({**environment,**overrides})
    except ValueError:
        raise ValueError('Invalid V3 configuration. Check enable flags, provider, storage and catalog configuration.') from None
    if enabled and banking and not legacy_agent and not settings.workflow_first_enabled:
        raise ValueError('Workflow-first was not enabled; refusing an implicit legacy banking launch.')
    return settings,overrides


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--legacy-agent',action='store_true',help='Explicit legacy A/B comparison only')
    parser.add_argument('--check-config',action='store_true',help='Validate effective settings without connecting to any service')
    args=parser.parse_args()
    try:
        settings,overrides=launch_settings(dotenv_values(Path(__file__).resolve().parents[1]/'.env',interpolate=False),os.environ,legacy_agent=args.legacy_agent)
    except ValueError as exc:
        parser.error(str(exc))
    print(f'V3 config: enabled={str(settings.enabled).lower()}, banking={str(settings.mock_banking_enabled).lower()}, banking_provider={settings.banking_provider}, workflow_first={str(settings.workflow_first_enabled).lower()}, financial={str(settings.financial_workflows_enabled).lower()}, catalog={settings.tool_catalog_mode}, context={settings.context_profile}, provider={settings.intelligence_provider}, model={settings.model}',flush=True)
    if args.check_config:
        raise SystemExit(0)
    os.environ.update(overrides)
    server = uvicorn.Server(uvicorn.Config('app.main:app', host=args.host, port=args.port,
                                          proxy_headers=False, loop='none', workers=1))
    # Calling serve() directly avoids Uvicorn overriding the Windows loop factory.
    if os.name == 'nt':
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(server.serve())


if __name__ == "__main__":
    main()
