"""
VPS.org CLI — deploy apps to your VPS with a single command.

Usage:
    vps login           Authenticate with your API token
    vps link            Link this project to a VPS server
    vps deploy          Deploy the current project
    vps deployments     List deployment history
    vps logs [UUID]     Show deployment logs
    vps env list        List environment variables
    vps env set K=V     Set environment variables
    vps env rm KEY      Remove an environment variable
    vps ssh             SSH into the linked server
"""
import os
import sys
import time

import click

from vps_cli import __version__
from vps_cli.config import (
    get_api_token, set_api_token, get_api_url, set_api_url,
    load_link, save_link, load_yaml, save_yaml,
)
from vps_cli.client import VPSClient, APIError


def get_client():
    token = get_api_token()
    if not token:
        click.echo('Not logged in. Run `vps login` first.', err=True)
        sys.exit(1)
    return VPSClient(token)


def require_link():
    link = load_link()
    if not link:
        click.echo('Project not linked. Run `vps link` first.', err=True)
        sys.exit(1)
    return link


# ─── Main group ──────────────────────────────────────────────

@click.group()
@click.version_option(__version__, prog_name='vps')
def main():
    """VPS.org CLI — deploy apps to your VPS."""
    pass


# ─── vps login ───────────────────────────────────────────────

@main.command()
@click.option('--token', prompt='API Token', hide_input=True,
              help='Your VPS.org API token (vps_...)')
@click.option('--api-url', default=None, help='Custom API URL (default: https://admin.vps.org)')
def login(token, api_url):
    """Authenticate with your VPS.org API token."""
    token = token.strip()
    if not token.startswith('vps_'):
        click.echo('Warning: token should start with "vps_"', err=True)

    if api_url:
        set_api_url(api_url)

    # Verify token works
    client = VPSClient(token, api_url)
    try:
        servers = client.list_servers()
        set_api_token(token)
        count = len(servers.get('results', servers)) if isinstance(servers, dict) else len(servers)
        click.echo(f'Logged in successfully. {count} server(s) found.')
    except APIError as e:
        click.echo(f'Login failed: {e.detail}', err=True)
        sys.exit(1)


# ─── vps link ────────────────────────────────────────────────

@main.command()
@click.option('--server', 'server_uuid', default=None, help='Server UUID to link to')
def link(server_uuid):
    """Link this project directory to a VPS server."""
    client = get_client()

    if server_uuid:
        # Direct link
        try:
            server = client.get_server(server_uuid)
        except APIError:
            click.echo(f'Server {server_uuid} not found.', err=True)
            sys.exit(1)
    else:
        # Interactive: list servers and let user pick
        servers_data = client.list_servers()
        servers = servers_data.get('results', servers_data)
        if isinstance(servers, dict):
            servers = [servers]

        if not servers:
            click.echo('No servers found. Create a server at https://admin.vps.org first.', err=True)
            sys.exit(1)

        click.echo('Your servers:')
        for i, s in enumerate(servers):
            hostname = s.get('hostname', 'unnamed')
            uuid = s.get('uuid', '')
            status = s.get('status', '')
            ip = s.get('ip_address', s.get('ipv4', ''))
            click.echo(f'  [{i+1}] {hostname} ({ip}) — {status} [{uuid[:8]}]')

        choice = click.prompt('Select a server', type=int, default=1)
        if choice < 1 or choice > len(servers):
            click.echo('Invalid selection.', err=True)
            sys.exit(1)

        server = servers[choice - 1]

    save_link({
        'server_uuid': server.get('uuid'),
        'hostname': server.get('hostname', ''),
    })

    click.echo(f'Linked to {server.get("hostname", server.get("uuid"))}')

    # Generate vps.yaml if it doesn't exist
    yaml_data = load_yaml()
    if not yaml_data:
        click.echo('No vps.yaml found. Creating a template...')
        name = click.prompt('App name', default=os.path.basename(os.getcwd()))
        app_type = click.prompt('App type', type=click.Choice(['python', 'node', 'static']), default='python')

        defaults = {
            'python': {
                'version': '3.12',
                'build': ['pip install -r requirements.txt'],
                'start': 'gunicorn app.wsgi:application --workers 3 --bind 127.0.0.1:8000',
                'port': 8000,
            },
            'node': {
                'version': '20',
                'build': ['npm install'],
                'start': 'node index.js',
                'port': 3000,
            },
            'static': {
                'version': '',
                'build': [],
                'start': '',
                'port': 80,
            },
        }

        d = defaults[app_type]
        template = {
            'name': name,
            'type': app_type,
        }
        if d['version']:
            template['version'] = d['version']
        if d['build']:
            template['build'] = d['build']
        if d['start']:
            template['start'] = d['start']
        template['port'] = d['port']
        template['git_repo'] = ''
        template['git_branch'] = 'main'

        save_yaml(template)
        click.echo(f'Created vps.yaml — edit it with your project settings, then run `vps deploy`.')


# ─── vps deploy ──────────────────────────────────────────────

@main.command()
@click.option('--commit', default='', help='Git commit hash to deploy')
def deploy(commit):
    """Deploy the current project to your linked VPS."""
    client = get_client()
    link_data = require_link()
    yaml_data = load_yaml()

    if not yaml_data:
        click.echo('No vps.yaml found. Run `vps link` or create one manually.', err=True)
        sys.exit(1)

    if not yaml_data.get('git_repo'):
        click.echo('Error: git_repo is required in vps.yaml', err=True)
        sys.exit(1)

    server_uuid = link_data['server_uuid']

    # Create or update deploy config
    config_data = {
        'server_uuid': server_uuid,
        'name': yaml_data.get('name', 'app'),
        'app_type': yaml_data.get('type', 'python'),
        'runtime_version': str(yaml_data.get('version', '')),
        'start_command': yaml_data.get('start', ''),
        'build_commands': yaml_data.get('build', []),
        'domain': yaml_data.get('domain', ''),
        'port': yaml_data.get('port', 8000),
        'deploy_path': yaml_data.get('path', ''),
        'exclude_paths': yaml_data.get('exclude', []),
        'git_repo': yaml_data.get('git_repo', ''),
        'git_branch': yaml_data.get('git_branch', 'main'),
    }

    # Env vars from yaml (non-sensitive ones)
    env_from_yaml = yaml_data.get('env', {})

    click.echo(f'Deploying {config_data["name"]} ({config_data["app_type"]})...')

    try:
        config = client.create_deploy_config(config_data)
    except APIError as e:
        click.echo(f'Error creating deploy config: {e.detail}', err=True)
        sys.exit(1)

    config_uuid = config['uuid']

    # Sync env vars from yaml if any
    if env_from_yaml:
        try:
            client.set_env(config_uuid, env_from_yaml)
        except APIError:
            pass  # Non-fatal

    # Trigger deployment
    try:
        deployment = client.trigger_deploy(config_uuid, commit)
    except APIError as e:
        click.echo(f'Error: {e.detail}', err=True)
        sys.exit(1)

    deploy_uuid = deployment['uuid']
    click.echo(f'Deployment {deploy_uuid[:8]} started.')

    # Poll for status
    _poll_deployment(client, deploy_uuid)


def _poll_deployment(client, deploy_uuid):
    """Poll deployment status and print progress."""
    seen_steps = set()
    spinner = ['|', '/', '-', '\\']
    spin_idx = 0

    while True:
        try:
            data = client.get_deployment(deploy_uuid)
        except APIError:
            click.echo('Error fetching deployment status.', err=True)
            break

        status = data['status']

        # Print new log steps
        for log in data.get('logs', []):
            step_key = f"{log['step']}:{log['status']}"
            if step_key not in seen_steps:
                seen_steps.add(step_key)
                icon = _status_icon(log['status'])
                click.echo(f'  {icon} {log["step"]}: {log.get("message", "")}')

        if status == 'completed':
            duration = data.get('duration')
            dur_str = f' in {duration:.0f}s' if duration else ''
            click.echo(f'\nDeployment completed successfully{dur_str}.')
            break
        elif status == 'failed':
            click.echo(f'\nDeployment failed: {data.get("error_message", "Unknown error")}', err=True)
            sys.exit(1)
        elif status == 'cancelled':
            click.echo('\nDeployment was cancelled.')
            break

        # Show spinner
        click.echo(f'\r  {spinner[spin_idx % 4]} deploying...', nl=False)
        spin_idx += 1
        time.sleep(3)


def _status_icon(status):
    return {
        'completed': click.style('OK', fg='green'),
        'failed': click.style('FAIL', fg='red'),
        'running': click.style('...', fg='yellow'),
        'skipped': click.style('SKIP', fg='cyan'),
    }.get(status, '  ')


# ─── vps deployments ─────────────────────────────────────────

@main.command()
@click.option('--limit', default=10, help='Number of deployments to show')
def deployments(limit):
    """List recent deployments."""
    client = get_client()
    data = client.list_deployments()
    results = data.get('results', data)
    if isinstance(results, dict):
        results = [results]

    if not results:
        click.echo('No deployments found.')
        return

    for d in results[:limit]:
        status_color = {
            'completed': 'green',
            'failed': 'red',
            'running': 'yellow',
            'pending': 'cyan',
            'cancelled': 'white',
        }.get(d['status'], 'white')

        status_str = click.style(d['status'].upper(), fg=status_color)
        uuid_short = d['uuid'][:8]
        name = d.get('config_name', '')
        host = d.get('server_hostname', '')
        created = d.get('created_at', '')[:19].replace('T', ' ')
        duration = d.get('duration')
        dur_str = f' ({duration:.0f}s)' if duration else ''

        click.echo(f'  {uuid_short}  {status_str:20s}  {name}  {host}  {created}{dur_str}')


# ─── vps logs ────────────────────────────────────────────────

@main.command()
@click.argument('uuid', required=False)
def logs(uuid):
    """Show logs for a deployment. Defaults to the latest."""
    client = get_client()

    if not uuid:
        # Get latest deployment
        data = client.list_deployments()
        results = data.get('results', data)
        if isinstance(results, dict):
            results = [results]
        if not results:
            click.echo('No deployments found.')
            return
        uuid = results[0]['uuid']

    try:
        log_entries = client.get_deployment_logs(uuid)
    except APIError as e:
        click.echo(f'Error: {e.detail}', err=True)
        sys.exit(1)

    if not log_entries:
        click.echo('No logs found for this deployment.')
        return

    for log in log_entries:
        icon = _status_icon(log['status'])
        step = log.get('step', '')
        msg = log.get('message', '')
        click.echo(f'  {icon} [{step}] {msg}')
        if log.get('output'):
            # Show first few lines of output
            lines = log['output'].strip().split('\n')
            for line in lines[:10]:
                click.echo(f'      {line}')
            if len(lines) > 10:
                click.echo(f'      ... ({len(lines) - 10} more lines)')


# ─── vps env ─────────────────────────────────────────────────

@main.group()
def env():
    """Manage environment variables on your VPS."""
    pass


@env.command('list')
def env_list():
    """List environment variables (values masked)."""
    client = get_client()
    link_data = require_link()

    # Find deploy config for this server
    config_uuid = _get_config_uuid(client, link_data['server_uuid'])
    if not config_uuid:
        click.echo('No deploy config found. Run `vps deploy` first.', err=True)
        sys.exit(1)

    data = client.list_env(config_uuid)
    env_vars = data.get('env', {})

    if not env_vars:
        click.echo('No environment variables set.')
        return

    for key, value in sorted(env_vars.items()):
        click.echo(f'  {key}={value}')


@env.command('set')
@click.argument('pairs', nargs=-1, required=True)
def env_set(pairs):
    """Set environment variables. Usage: vps env set KEY=VALUE [KEY2=VALUE2 ...]"""
    client = get_client()
    link_data = require_link()

    config_uuid = _get_config_uuid(client, link_data['server_uuid'])
    if not config_uuid:
        click.echo('No deploy config found. Run `vps deploy` first.', err=True)
        sys.exit(1)

    vars_dict = {}
    for pair in pairs:
        if '=' not in pair:
            click.echo(f'Invalid format: {pair}. Use KEY=VALUE', err=True)
            sys.exit(1)
        key, value = pair.split('=', 1)
        vars_dict[key.strip()] = value.strip()

    try:
        result = client.set_env(config_uuid, vars_dict)
        click.echo(result.get('message', 'Variables set.'))
    except APIError as e:
        click.echo(f'Error: {e.detail}', err=True)
        sys.exit(1)


@env.command('rm')
@click.argument('key')
def env_rm(key):
    """Remove an environment variable."""
    client = get_client()
    link_data = require_link()

    config_uuid = _get_config_uuid(client, link_data['server_uuid'])
    if not config_uuid:
        click.echo('No deploy config found. Run `vps deploy` first.', err=True)
        sys.exit(1)

    try:
        result = client.delete_env(config_uuid, key)
        click.echo(result.get('message', f'Variable "{key}" removed.'))
    except APIError as e:
        click.echo(f'Error: {e.detail}', err=True)
        sys.exit(1)


def _get_config_uuid(client, server_uuid):
    """Find the deploy config UUID for a given server."""
    configs = client.list_deploy_configs()
    results = configs.get('results', configs)
    if isinstance(results, dict):
        results = [results]
    for c in results:
        if c.get('server_uuid') == server_uuid or c.get('server_hostname'):
            return c['uuid']
    return None


# ─── vps ssh ─────────────────────────────────────────────────

@main.command()
def ssh():
    """SSH into the linked VPS server."""
    client = get_client()
    link_data = require_link()

    try:
        server = client.get_server(link_data['server_uuid'])
    except APIError:
        click.echo('Could not fetch server details.', err=True)
        sys.exit(1)

    # Get IP address
    ip = server.get('ip_address') or server.get('ipv4', '')
    if not ip:
        # Try nested IP addresses
        ips = server.get('ip_addresses', [])
        for ip_obj in ips:
            if ip_obj.get('version') == 4:
                ip = ip_obj.get('ip')
                break
        if not ip and ips:
            ip = ips[0].get('ip', '')

    if not ip:
        click.echo('No IP address found for this server.', err=True)
        sys.exit(1)

    user = server.get('username', 'root')
    click.echo(f'Connecting to {link_data.get("hostname", "")} ({ip})...')
    os.execvp('ssh', ['ssh', f'{user}@{ip}'])


if __name__ == '__main__':
    main()
