"""Approval and download integrity tests. No real network or installation."""
import contextlib,copy,hashlib,io,pathlib,tempfile,unittest
from unittest import mock
from py4cl3 import setup


def fixture():
    data=b'approved-artifact'
    item=dict(kind='wheel',name='example',version='1',filename='example-1-py3-none-any.whl',
        size=len(data),sha256=hashlib.sha256(data).hexdigest(),url='https://files.pythonhosted.org/approved.whl',publisher={'home':'https://example.invalid'})
    return dict(schema='py4cl3-setup-v1',platform='Linux x86_64 CPython 3.9',artifacts=[item],redirect_hosts=['files.pythonhosted.org']),data


class SetupApprovalTests(unittest.TestCase):
    def test_plan_lists_all_downloads_without_network_or_execution(self):
        plan=setup.load_plan();output=io.StringIO()
        with mock.patch.object(setup.urllib.request,'build_opener',side_effect=AssertionError('network')),mock.patch.object(setup.subprocess,'run',side_effect=AssertionError('execution')),contextlib.redirect_stdout(output):setup.print_plan(plan)
        for item in plan['artifacts']:
            for field in ['name','version','url','size','sha256']:self.assertIn(str(item[field]),output.getvalue())
    def test_absent_wrong_and_stale_approval_precedes_all_side_effects(self):
        plan,_=fixture()
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            for approval in [None,'','0'*64]:
                with mock.patch.object(setup.urllib.request,'build_opener',side_effect=AssertionError('network')),mock.patch.object(setup.subprocess,'run',side_effect=AssertionError('execution')),self.assertRaises(setup.ApprovalRequired):setup.install(plan,approval,root)
                self.assertEqual(list(root.iterdir()),[])
            changed=copy.deepcopy(plan);changed['artifacts'][0]['size']+=1
            with self.assertRaises(setup.ApprovalRequired):setup.install(changed,setup.digest(plan),root)
    def test_helper_cannot_download_without_approval_or_add_artifact(self):
        plan,_=fixture();item=plan['artifacts'][0]
        with tempfile.TemporaryDirectory() as directory,mock.patch.object(setup.urllib.request,'build_opener',side_effect=AssertionError('network')):
            with self.assertRaises(setup.ApprovalRequired):setup.fetch(item,plan,pathlib.Path(directory))
            bad=dict(item,url='https://files.pythonhosted.org/unlisted.whl')
            with self.assertRaises(setup.ApprovalRequired):setup.fetch(bad,plan,pathlib.Path(directory),setup.digest(plan))
    def test_digest_binds_sources_versions_sizes_hashes_and_redirects(self):
        plan,_=fixture()
        for key,value in [('version','2'),('url','https://files.pythonhosted.org/other.whl'),('size',123),('sha256','0'*64)]:
            changed=copy.deepcopy(plan);changed['artifacts'][0][key]=value;self.assertNotEqual(setup.digest(plan),setup.digest(changed))
        changed=copy.deepcopy(plan);changed['redirect_hosts'].append('other.invalid');self.assertNotEqual(setup.digest(plan),setup.digest(changed))
        changed=copy.deepcopy(plan);changed['generated_files']={'assets/config':'changed'};self.assertNotEqual(setup.digest(plan),setup.digest(changed))
    def test_undeclared_plaintext_and_credential_redirects_rejected(self):
        plan,_=fixture()
        for url in ['https://evil.invalid/file','http://files.pythonhosted.org/file','https://name:secret@files.pythonhosted.org/file']:
            with self.assertRaises(ValueError):setup.DeclaredRedirects(plan).redirect_request(None,None,302,'',{},url)
    def test_size_hash_and_cache_integrity_are_enforced(self):
        plan,data=fixture();item=plan['artifacts'][0]
        for content in [data,data+b'extra',b'x'*len(data)]:
            with tempfile.TemporaryDirectory() as directory:
                response=io.BytesIO(content);response.geturl=lambda:item['url'];opener=mock.Mock();opener.open.return_value=response
                with mock.patch.object(setup.urllib.request,'build_opener',return_value=opener):
                    if content==data:
                        path=setup.fetch(item,plan,pathlib.Path(directory),setup.digest(plan));self.assertEqual(path.read_bytes(),data)
                        with mock.patch.object(setup.urllib.request,'build_opener',side_effect=AssertionError('redownload')):self.assertEqual(setup.fetch(item,plan,pathlib.Path(directory),setup.digest(plan)),path)
                        path.write_bytes(b'tampered')
                        with self.assertRaises(ValueError):setup.fetch(item,plan,pathlib.Path(directory),setup.digest(plan))
                    else:
                        with self.assertRaises(ValueError):setup.fetch(item,plan,pathlib.Path(directory),setup.digest(plan))
                        self.assertEqual(list(pathlib.Path(directory).iterdir()),[])



class LibraryArchiveTests(unittest.TestCase):
    def test_only_declared_library_bytes_and_links_are_extracted(self):
        import tarfile
        data=b'library';out=io.BytesIO()
        with tarfile.open(fileobj=out,mode='w:gz') as archive:
            member=tarfile.TarInfo('./usr/lib/libexample.so.1.0');member.size=len(data);archive.addfile(member,io.BytesIO(data))
            link=tarfile.TarInfo('./usr/lib/libexample.so.1');link.type=tarfile.SYMTYPE;link.linkname='libexample.so.1.0';archive.addfile(link)
            hook=tarfile.TarInfo('./postinst');hook.size=7;archive.addfile(hook,io.BytesIO(b'ignored'))
        expected=[dict(filename='./usr/lib/libexample.so.1.0',size=len(data),sha256=hashlib.sha256(data).hexdigest()),dict(filename='./usr/lib/libexample.so.1',linkname='libexample.so.1.0')]
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory);destination=root/'libs'
            with mock.patch.object(setup,'deb_data',return_value=out.getvalue()):
                setup.extract_libraries(dict(archive_members=expected),root/'unused',destination)
                self.assertEqual(sorted(p.name for p in destination.iterdir()),['libexample.so.1','libexample.so.1.0'])
                self.assertEqual((destination/'libexample.so.1').read_bytes(),data)
                expected[0]['sha256']='0'*64
                with self.assertRaises(ValueError):setup.extract_libraries(dict(archive_members=expected),root/'unused',root/'bad')
                self.assertFalse((root/'bad').exists())
    def test_manifest_rejects_library_path_escape_and_undeclared_target(self):
        plan,_=fixture();item=plan['artifacts'][0];item.update(kind='system-deb',filename='example.deb')
        for member in [dict(filename='../libexample.so.1',size=1,sha256='0'*64),dict(filename='libexample.so.1',linkname='../outside'),dict(filename='libexample.so.1',size=1,sha256='invalid')]:
            item['archive_members']=[member]
            with tempfile.TemporaryDirectory() as directory:
                root=pathlib.Path(directory);(root/'setup-lock.json').write_text(setup.canonical(plan).decode())
                with self.assertRaises(ValueError):setup.load_plan(root)

if __name__=='__main__':unittest.main()
