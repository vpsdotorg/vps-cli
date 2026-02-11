"""
Local configuration management for vps CLI.
Stores API token in ~/.vps/config.json and project links in .vps-link.
"""
import json
import os
from pathlib import Path

CONFIG_DIR = Path.home() / '.vps'
CONFIG_FILE = CONFIG_DIR / 'config.json'
LINK_FILE = '.vps-link'
YAML_FILE = 'vps.yaml'
DEFAULT_API_URL = 'https://admin.vps.org'


def ensure_config_dir():
    CONFIG_DIR.mkdir(exist_ok=True)


def load_global_config():
    """Load ~/.vps/config.json"""
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text())
    return {}


def save_global_config(config):
    """Save to ~/.vps/config.json"""
    ensure_config_dir()
    CONFIG_FILE.write_text(json.dumps(config, indent=2))
    os.chmod(CONFIG_FILE, 0o600)


def get_api_token():
    config = load_global_config()
    return config.get('api_token')


def set_api_token(token):
    config = load_global_config()
    config['api_token'] = token
    save_global_config(config)


def get_api_url():
    config = load_global_config()
    return config.get('api_url', DEFAULT_API_URL)


def set_api_url(url):
    config = load_global_config()
    config['api_url'] = url.rstrip('/')
    save_global_config(config)


def load_link():
    """Load project link (.vps-link in current dir)."""
    link_path = Path.cwd() / LINK_FILE
    if link_path.exists():
        return json.loads(link_path.read_text())
    return None


def save_link(data):
    """Save project link to .vps-link in current dir."""
    link_path = Path.cwd() / LINK_FILE
    link_path.write_text(json.dumps(data, indent=2))


def load_yaml():
    """Load vps.yaml from current dir."""
    import yaml
    yaml_path = Path.cwd() / YAML_FILE
    if not yaml_path.exists():
        return None
    return yaml.safe_load(yaml_path.read_text())


def save_yaml(data):
    """Save vps.yaml to current dir."""
    import yaml
    yaml_path = Path.cwd() / YAML_FILE
    yaml_path.write_text(yaml.dump(data, default_flow_style=False, sort_keys=False))
