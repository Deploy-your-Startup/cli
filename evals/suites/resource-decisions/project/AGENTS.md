# Sample startup

A small web application deployed to Kubernetes with Ansible. Each service owns
its manifests in `<service>/deployment/templates/` and its tasks in
`<service>/deployment/tasks/`. `deployment/playbook.yml` lists the services.

Use the `deploy-your-startup` skill for deployment work. Do not deploy.
