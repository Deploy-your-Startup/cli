"""
GitHub repository deployment module for creating repositories from templates.
"""

import http.server
import json
import os
import socketserver
import subprocess
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import httpx

from cli import wizard_output as ui
from cli.ansible_bin import ansible_bin

REDIRECT_URI = "http://localhost:8080/callback"
ACCESS_TOKEN = None
httpd = None


def _oauth_client_id():
    client_id = os.getenv("GITHUB_CLIENT_ID")
    if not client_id:
        raise RuntimeError(
            "Missing GITHUB_CLIENT_ID. Configure GitHub OAuth credentials before using startup deploy."
        )
    return client_id


def _oauth_client_secret():
    client_secret = os.getenv("GITHUB_CLIENT_SECRET")
    if not client_secret:
        raise RuntimeError(
            "Missing GITHUB_CLIENT_SECRET. Configure GitHub OAuth credentials before using startup deploy."
        )
    return client_secret


class OAuthHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        global ACCESS_TOKEN  # noqa: PLW0603 — the callback handler has no
        # other way back to the waiting main thread
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")
            return

        code = urllib.parse.parse_qs(parsed.query).get("code", [None])[0]
        if not code:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"Missing code")
            return

        # Exchange code for access token
        try:
            token_res = httpx.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": _oauth_client_id(),
                    "client_secret": _oauth_client_secret(),
                    "code": code,
                    "redirect_uri": REDIRECT_URI,
                },
            )
            token_res.raise_for_status()
            ACCESS_TOKEN = token_res.json().get("access_token")
            # The token itself stays out of the terminal - it grants everything
            # the OAuth scope covers, and this runs where scrollback is kept.
            ui.success("Access token received")
        # Top-level boundary: any failure here is reported to the user and
        # handled, never surfaced as a traceback.
        except Exception as e:  # noqa: BLE001
            ui.error(f"Error while fetching token: {e}")
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"Token fetch failed")
            return

        # Show success message in browser
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<h1>Login successful! You may close this window.</h1>")

        # Stop the callback server
        if httpd is not None:
            threading.Thread(target=httpd.shutdown).start()


def start_callback_server():
    global httpd  # noqa: PLW0603 — shutdown() is called from another thread
    handler = OAuthHandler
    httpd = socketserver.TCPServer(("", 8080), handler)
    ui.info("Waiting for GitHub callback at http://localhost:8080/callback ...")
    httpd.serve_forever()


def start_oauth():
    auth_url = f"https://github.com/login/oauth/authorize?client_id={_oauth_client_id()}&redirect_uri={REDIRECT_URI}&scope=repo,workflow"
    ui.info("Opening browser for GitHub login...")
    webbrowser.open(auth_url)


def run_ansible_deploy(
    token,
    repo_name,
    repo_description,
    repo_private,
    template_owner,
    template_repo,
    verbose=False,
):
    """
    Run the Ansible deployment playbook with the given parameters.

    Args:
        token (str): GitHub access token
        repo_name (str): Name of the repository to create
        repo_description (str): Description of the repository
        repo_private (bool): Whether the repository should be private
        template_owner (str): Owner of the template repository
        template_repo (str): Name of the template repository
        verbose (bool): Whether to enable verbose output

    Returns:
        bool: True if deployment was successful, False otherwise
    """
    ui.info("Running Ansible deployment...")
    env = os.environ.copy()
    env["GITHUB_USER_TOKEN"] = token

    # Look for the playbook file in various locations
    current_file_dir = Path(__file__).resolve().parent
    possible_playbook_paths = [
        Path.cwd() / "playbook.yml",  # Current directory
        Path.cwd()
        / "deployment"
        / "playbook.yml",  # Current directory's deployment subfolder
        current_file_dir / "playbook.yml",  # Same directory as this script
        current_file_dir / ".." / "playbook.yml",  # Parent directory
        current_file_dir / ".." / ".." / "playbook.yml",  # Grandparent directory
        current_file_dir
        / ".."
        / ".."
        / "deployment"
        / "playbook.yml",  # Grandparent's deployment subfolder
    ]

    # Find the first playbook that exists
    playbook_path = None
    for path in possible_playbook_paths:
        if path.exists():
            playbook_path = path
            break

    if not playbook_path:
        # If playbook not found, generate a simple one in the current directory
        playbook_path = Path.cwd() / "playbook.yml"
        generate_default_playbook(playbook_path, verbose)

    # Get the directory containing the playbook
    playbook_dir = playbook_path.parent

    try:
        # The token travels only through the child environment. JSON keeps
        # descriptions and other public values intact regardless of quoting.
        cmd = [
            ansible_bin("ansible-playbook"),
            str(playbook_path.resolve()),
            "--extra-vars",
            json.dumps(
                {
                    "github_token": "{{ lookup('ansible.builtin.env', 'GITHUB_USER_TOKEN') }}",
                    "repo_name": repo_name,
                    "repo_description": repo_description,
                    "repo_private": repo_private,
                    "template_owner": template_owner,
                    "template_repo": template_repo,
                }
            ),
        ]

        if verbose:
            ui.info(f"Using playbook at: {playbook_path}")
            ui.info(f"Running command: {' '.join(cmd)}")

        subprocess.run(
            cmd,
            check=True,
            env=env,
            cwd=str(playbook_dir),  # Run from the playbook directory
        )
        return True
    except subprocess.CalledProcessError as e:
        ui.error(f"Ansible deployment failed: {e}")
        return False


def generate_default_playbook(path, verbose=False):
    """
    Generate a default playbook if none exists.

    Args:
        path (Path): Path where the playbook should be created
        verbose (bool): Whether to enable verbose output
    """
    if verbose:
        ui.info(f"No existing playbook found. Generating a default one at {path}")

    default_playbook = """---
# Default playbook for GitHub repository creation
- name: Create GitHub repository from template
  hosts: localhost
  connection: local
  gather_facts: no

  vars:
    github_token: "{{ lookup('ansible.builtin.env', 'GITHUB_USER_TOKEN') }}"
    repo_name: "{{ repo_name }}"
    repo_description: "{{ repo_description | default('Created by DeployYourStartup.com') }}"
    repo_private: "{{ repo_private | default('true') }}"
    template_owner: "{{ template_owner | default('Deploy-your-Startup') }}"
    template_repo: "{{ template_repo | default('django-backend-template') }}"

  tasks:
    - name: Create GitHub repository from template
      uri:
        url: "https://api.github.com/repos/{{ template_owner }}/{{ template_repo }}/generate"
        method: POST
        headers:
          Authorization: "Bearer {{ github_token }}"
          Accept: "application/vnd.github.v3+json"
        body_format: json
        body:
          name: "{{ repo_name }}"
          description: "{{ repo_description }}"
          private: "{{ repo_private }}"
        status_code: [201]
      no_log: true

    - name: Success message
      debug:
        msg: "Successfully created repository {{ repo_name }} from template {{ template_owner }}/{{ template_repo }}"
"""

    # Create the playbook file
    path.write_text(default_playbook)
    if verbose:
        ui.success("Default playbook generated successfully")


def deploy_github_repo(
    repo_name,
    repo_description,
    repo_private=True,
    template_owner="Deploy-your-Startup",
    template_repo="django-backend-template",
    verbose=False,
):
    """
    Deploy a GitHub repository from a template using the OAuth flow.

    Args:
        repo_name (str): Name of the repository to create
        repo_description (str): Description of the repository
        repo_private (bool): Whether the repository should be private
        template_owner (str): Owner of the template repository
        template_repo (str): Name of the template repository
        verbose (bool): Whether to enable verbose output

    Returns:
        int: Exit code (0 for success, 1 for failure)
    """
    global ACCESS_TOKEN  # noqa: PLW0603 — reset the OAuth handshake result
    ACCESS_TOKEN = None

    try:
        _oauth_client_id()
        _oauth_client_secret()
    except RuntimeError as exc:
        ui.error(str(exc))
        return 1

    # 1. Start the callback server in a background thread
    server_thread = threading.Thread(target=start_callback_server)
    server_thread.daemon = True  # Make thread exit when main thread exits
    server_thread.start()

    # 2. Open the GitHub OAuth login page
    start_oauth()

    # 3. Wait until the token has been received
    server_thread.join()

    if ACCESS_TOKEN is not None:
        success = run_ansible_deploy(
            ACCESS_TOKEN,
            repo_name,
            repo_description,
            repo_private,
            template_owner,
            template_repo,
            verbose,
        )
        return 0 if success else 1
    else:
        ui.error("No access token received – exiting.")
        return 1
