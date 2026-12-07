from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from test_security import d, DIGEST, manifest, task


class DevJWT(unittest.TestCase):
    def setUp(self):
        self.m = manifest()
        self.m['accountId'] = '811668436784'
        self.m['region'] = 'us-east-1'
        self.path = '/config/common/global-appvar/JWT_ISSUER_POLICIES'
        self.m['devJwtParameters'] = {'example-v6': [self.path]}
        for key in ('taskRoleArn', 'deployRoleArn', 'executionRoleArn'):
            self.m[key] = self.m[key].replace('111111111111', self.m['accountId'])

    def load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'dev.json'
            path.write_text(json.dumps(self.m))
            return d.read_manifest(path)

    def render(self, original):
        return d.task_request(self.load(), original, [], {'example-v6': 'new@' + DIGEST})

    def test_existing_secrets_and_sidecar_survive_repeated_render(self):
        original = task(self.m)
        sidecar = {'name': 'proxy', 'image': 'proxy@' + DIGEST}
        original['containerDefinitions'].append(sidecar)
        before = deepcopy(original)
        result = self.render(original)
        self.assertEqual(original, before)
        app, proxy = result['containerDefinitions']
        self.assertEqual(proxy, sidecar)
        self.assertEqual(app['secrets'][:-1], original['containerDefinitions'][0]['secrets'])
        self.assertEqual(app['secrets'][-1], {'name': 'JWT_ISSUER_POLICIES',
                         'valueFrom': d.arn(self.m, 'ssm', 'parameter' + self.path)})
        self.assertEqual(self.render(dict(result, status='ACTIVE')), result)

    def test_rejects_wrong_environment_and_unrelated_secrets(self):
        self.m.update(environment='prod', branch='master')
        with self.assertRaises(d.DeployError):
            self.load()
        self.m.update(environment='dev', branch='develop')
        self.m['devJwtParameters']['example-v6'] = ['/config/identity-api-v6/appvar/AUTH_SECRET']
        with self.assertRaises(d.DeployError):
            self.load()

    def test_identity_can_adopt_only_its_reviewed_role_from_no_role(self):
        self.m.update(repository='github.com/topcoder-platform/identity-api-v6',
                      service='identity-api-v6', taskFamily='identity-api-v6',
                      taskRoleArn='arn:aws:iam::811668436784:role/identity-api-v6-dev-signing-task')
        original = task(self.m)
        original.pop('taskRoleArn')
        self.assertEqual(self.render(original)['taskRoleArn'], self.m['taskRoleArn'])
        original['taskRoleArn'] = 'arn:aws:iam::811668436784:role/other'
        with self.assertRaises(d.DeployError):
            self.render(original)
