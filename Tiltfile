# test-services Tiltfile (monorepo: node-api + python-api)
# Loaded by platform/Tiltfile.data-plane when --test-services is set.

def deploy_test_services(opts):
    """Deploy the test Node.js and Python API services for incident testing."""
    docker_platform = opts.get('docker_platform', 'linux/amd64')
    port_node_api = opts.get('port_node_api', '8102')
    port_python_api = opts.get('port_python_api', '8103')

    # ── Node API ──
    docker_build(
        ref='test-node-api',
        context='../test-services/node-api',
        dockerfile='../test-services/node-api/Dockerfile',
        platform=docker_platform,
    )
    k8s_yaml('../test-services/node-api/k8s/manifests.yaml')
    k8s_resource(
        'test-node-api',
        port_forwards=[port_node_api + ':8081'],
        labels=['test-workloads'],
        resource_deps=['test-workloads-ns'],
    )

    # ── Python API ──
    docker_build(
        ref='test-python-api',
        context='../test-services/python-api',
        dockerfile='../test-services/python-api/Dockerfile',
        platform=docker_platform,
    )
    k8s_yaml('../test-services/python-api/k8s/manifests.yaml')
    k8s_resource(
        'test-python-api',
        port_forwards=[port_python_api + ':8082'],
        labels=['test-workloads'],
        resource_deps=['test-workloads-ns'],
    )
