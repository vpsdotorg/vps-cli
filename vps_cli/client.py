"""
API client for admin.vps.org REST API.
"""
import sys
import requests

from vps_cli.config import get_api_token, get_api_url


class APIError(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f'API error {status_code}: {detail}')


class VPSClient:
    def __init__(self, token=None, api_url=None):
        self.token = token or get_api_token()
        self.api_url = (api_url or get_api_url()).rstrip('/')
        self.base = f'{self.api_url}/api/v1'

    def _headers(self):
        return {
            'Authorization': f'Bearer {self.token}',
            'Content-Type': 'application/json',
        }

    def _request(self, method, path, **kwargs):
        url = f'{self.base}{path}'
        try:
            resp = getattr(requests, method)(url, headers=self._headers(), **kwargs)
        except requests.ConnectionError:
            print(f'Error: Could not connect to {self.api_url}', file=sys.stderr)
            sys.exit(1)

        if resp.status_code == 401:
            print('Error: Invalid or expired API token. Run `vps login` to authenticate.', file=sys.stderr)
            sys.exit(1)
        if resp.status_code == 403:
            detail = resp.json().get('detail', 'Permission denied')
            print(f'Error: {detail}', file=sys.stderr)
            sys.exit(1)

        if resp.status_code >= 400:
            try:
                detail = resp.json()
            except ValueError:
                detail = resp.text
            raise APIError(resp.status_code, detail)

        if resp.status_code == 204:
            return {}
        return resp.json()

    def get(self, path, **kwargs):
        return self._request('get', path, **kwargs)

    def post(self, path, data=None, **kwargs):
        return self._request('post', path, json=data, **kwargs)

    def put(self, path, data=None, **kwargs):
        return self._request('put', path, json=data, **kwargs)

    def delete(self, path, **kwargs):
        return self._request('delete', path, **kwargs)

    # --- Servers ---

    def list_servers(self):
        return self.get('/servers/')

    def get_server(self, uuid):
        return self.get(f'/servers/{uuid}/')

    # --- Deploy Configs ---

    def list_deploy_configs(self):
        return self.get('/deploy-configs/')

    def get_deploy_config(self, uuid):
        return self.get(f'/deploy-configs/{uuid}/')

    def create_deploy_config(self, data):
        return self.post('/deploy-configs/', data)

    def update_deploy_config(self, uuid, data):
        return self.put(f'/deploy-configs/{uuid}/', data)

    # --- Deployments ---

    def trigger_deploy(self, config_uuid, git_commit=''):
        return self.post(f'/deploy-configs/{config_uuid}/deploy/', {'git_commit': git_commit})

    def list_deployments(self):
        return self.get('/deployments/')

    def get_deployment(self, uuid):
        return self.get(f'/deployments/{uuid}/')

    def cancel_deployment(self, uuid):
        return self.post(f'/deployments/{uuid}/cancel/')

    def get_deployment_logs(self, uuid):
        return self.get(f'/deployments/{uuid}/logs/')

    # --- Env Vars ---

    def list_env(self, config_uuid):
        return self.get(f'/deploy-configs/{config_uuid}/env/')

    def set_env(self, config_uuid, vars_dict):
        return self.post(f'/deploy-configs/{config_uuid}/env/', {'vars': vars_dict})

    def delete_env(self, config_uuid, key):
        return self.delete(f'/deploy-configs/{config_uuid}/env/{key}/')
