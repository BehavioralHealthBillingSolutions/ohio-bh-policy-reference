"""The exclusion baseline must come from the base ref, not only the proposed tree.

Each test builds a throwaway Git repository containing synthetic content only.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

path=Path(__file__).resolve().parents[1]/'.github/scripts/validate_publication.py'
spec=importlib.util.spec_from_file_location('guard_baseline',path);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)

EXCLUSIONS='EXCLUDED_CONTENT_SHA256.json'
BLOCKED=b'synthetic stand-in for a complete excluded original\n'
BLOCKED_SHA=hashlib.sha256(BLOCKED).hexdigest()
OTHER_SHA=hashlib.sha256(b'another synthetic excluded original\n').hexdigest()


class ExclusionBaselineTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.addCleanup(tmp.cleanup)
        self.repo=Path(tmp.name);cwd=os.getcwd();self.addCleanup(os.chdir,cwd);os.chdir(self.repo)
        self.git('init','-q')
        self.write('PUBLICATION_MANIFEST.json',json.dumps({'preserved_sources':[]}))
        self.write('Managed Care Agreements/Excerpts/OMISSIONS.json','[]')

    def git(self,*args):
        return subprocess.check_output(['git','-c','user.name=test','-c','user.email=test@example.invalid',
                                        '-c','commit.gpgsign=false','-c','core.autocrlf=false',*args],cwd=self.repo)

    def write(self,name,data):
        target=self.repo/name;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data if isinstance(data,bytes) else data.encode())

    def exclusions(self,hashes):
        self.write(EXCLUSIONS,json.dumps({'purpose':'synthetic','sha256':hashes}))

    def commit(self,message):
        self.git('add','-A');self.git('commit','-q','--allow-empty','-m',message)
        return self.git('rev-parse','HEAD').decode().strip()

    def test_removed_hash_with_matching_blob_rejected(self):
        self.exclusions([BLOCKED_SHA,OTHER_SHA]);base=self.commit('base')
        self.exclusions([OTHER_SHA]);self.write('notes/renamed.txt',BLOCKED);head=self.commit('head')
        errors=guard.validate(base,head)
        self.assertIn('Excluded complete source content detected: notes/renamed.txt',errors)
        self.assertTrue(any(BLOCKED_SHA in e and 'removed' in e for e in errors))

    def test_removed_hash_alone_rejected(self):
        self.exclusions([BLOCKED_SHA,OTHER_SHA]);base=self.commit('base')
        self.exclusions([OTHER_SHA]);head=self.commit('head')
        errors=guard.validate(base,head)
        self.assertEqual(1,len(errors));self.assertIn(BLOCKED_SHA,errors[0])

    def test_deleted_exclusion_file_rejected(self):
        self.exclusions([BLOCKED_SHA]);base=self.commit('base')
        (self.repo/EXCLUSIONS).unlink();self.write('notes/renamed.txt',BLOCKED);head=self.commit('head')
        errors=guard.validate(base,head)
        self.assertIn('Excluded complete source content detected: notes/renamed.txt',errors)
        self.assertTrue(any(BLOCKED_SHA in e and 'removed' in e for e in errors))

    def test_added_hash_passes_and_applies(self):
        self.exclusions([OTHER_SHA]);base=self.commit('base')
        self.exclusions([OTHER_SHA,BLOCKED_SHA]);head=self.commit('head')
        self.assertEqual([],guard.validate(base,head))
        self.write('notes/renamed.txt',BLOCKED);later=self.commit('later')
        self.assertEqual(['Excluded complete source content detected: notes/renamed.txt'],guard.validate(base,later))

    def test_base_without_exclusion_file_passes(self):
        base=self.commit('base')
        self.exclusions([OTHER_SHA]);head=self.commit('head')
        self.assertEqual([],guard.validate(base,head))

    def test_override_permits_removal(self):
        self.exclusions([BLOCKED_SHA,OTHER_SHA]);base=self.commit('base')
        self.exclusions([OTHER_SHA]);self.write('notes/renamed.txt',BLOCKED);head=self.commit('head')
        self.assertEqual([],guard.validate(base,head,allow_exclusion_removal=True))

    def test_override_is_an_explicit_cli_flag_off_by_default(self):
        self.assertFalse(guard.parse_args(['--base','a']).allow_exclusion_removal)
        self.assertTrue(guard.parse_args(['--base','a','--allow-exclusion-removal']).allow_exclusion_removal)


if __name__=='__main__':unittest.main()
