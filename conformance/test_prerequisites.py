"""Read-only, actionable dependency failures."""
import contextlib,io,unittest
from unittest import mock
from py4cl3 import prerequisites as p
class PrerequisiteTests(unittest.TestCase):
    def test_missing_dependencies_identify_python_and_asset_path(self):
        with mock.patch.object(p.platform,'system',return_value='Linux'),mock.patch.object(p.shutil,'which',return_value='/trusted/sbcl'),mock.patch.object(p.ctypes.util,'find_library',return_value='libpython'),mock.patch.object(p.importlib.metadata,'version',side_effect=p.importlib.metadata.PackageNotFoundError),mock.patch.object(p.pathlib.Path,'glob',return_value=[]),mock.patch.dict(p.os.environ,{},clear=True):text='\n'.join(p.check('text-embedding'))
        for name in ['sentence-transformers','torch',p.sys.executable,'PY4CL3_ASSET_TEXT_EMBEDDING_MODEL']:self.assertIn(name,text)
    def test_other_platform_refuses_linux_binaries(self):
        with mock.patch.object(p.platform,'system',return_value='Darwin'),mock.patch.object(p.shutil,'which',return_value='/trusted/sbcl'),mock.patch.object(p.ctypes.util,'find_library',return_value='libpython'),mock.patch.object(p.importlib.metadata,'version',return_value='1'):text='\n'.join(p.check('numpy'))
        self.assertIn('must not be used on Darwin',text)
    def test_cli_reports_failure_without_installing(self):
        output=io.StringIO()
        with mock.patch.object(p.sys,'argv',['check','text-embedding']),mock.patch.object(p,'check',return_value=['Install example and put it on PATH']),contextlib.redirect_stderr(output),self.assertRaises(SystemExit) as error:p.main()
        self.assertEqual(error.exception.code,2)
        self.assertIn('nothing was downloaded or installed',output.getvalue());self.assertIn('Declining it leaves your environment unchanged',output.getvalue())
    def test_missing_qt_library_is_named_before_gui_execution(self):
        with mock.patch.object(p.platform,'system',return_value='Linux'),mock.patch.object(p.shutil,'which',return_value='/trusted/sbcl'),mock.patch.object(p.ctypes.util,'find_library',return_value='libpython'),mock.patch.object(p.importlib.metadata,'version',return_value='1'),mock.patch.object(p,'library_exists',return_value=False),mock.patch.dict(p.os.environ,{'DISPLAY':':1'}):text='\n'.join(p.check('qt'))
        self.assertIn('libxcb-cursor.so.0',text);self.assertIn('LD_LIBRARY_PATH',text)
