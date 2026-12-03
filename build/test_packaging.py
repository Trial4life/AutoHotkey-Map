"""Offline packaging regressions. Synthetic archive tests are not upstream verification."""
import io,json,tempfile,unittest,zipfile
from pathlib import Path
from acquire_runtime import acquire, verify_archive
from build_release import ROOT, digest, build, payload


def sample(entries):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name,raw in entries:z.writestr(name,raw)
    return out.getvalue()

class Packaging(unittest.TestCase):
    def test_archive_and_failures(self):
        entries=[('python.exe',b'fixture only'),('LICENSE.txt',b'license fixture')]
        raw=sample(entries);origin=b'fixture origin'
        pins={'upstream_archive_size_limit':10000,'expected_upstream_sha256':digest(raw),'files':{n:digest(b) for n,b in entries}|{'ORIGIN.txt':digest(origin)}}
        self.assertEqual(verify_archive(raw,pins,origin),dict(entries)|{'ORIGIN.txt':origin})
        for bad,pin,o in [(raw+b'!',pins,origin),(raw,pins,b'changed'),(raw,pins|{'upstream_archive_size_limit':1},origin)]:
            with self.assertRaises(ValueError):verify_archive(bad,pin,o)
        for items in [entries+[('../escape',b'x')],entries[:1], [('python.exe',b'changed'),entries[1]]]:
            wrong=sample(items)
            with self.assertRaises(ValueError):verify_archive(wrong,pins|{'expected_upstream_sha256':digest(wrong)},origin)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'build').mkdir();(root/'build/python-runtime.json').write_text(json.dumps(pins));(root/'build/runtime-origin.txt').write_bytes(origin)
            arc=root/'official-fixture.zip';arc.write_bytes(raw);dest=root/'runtime/python'
            acquire(dest,arc,root)
            self.assertEqual({p.name:p.read_bytes() for p in dest.iterdir()},dict(entries)|{'ORIGIN.txt':origin})
            with self.assertRaises(ValueError):acquire(dest,arc,root)
            arc.write_bytes(raw+b'!');bad=root/'failed'
            with self.assertRaises(ValueError):acquire(bad,arc,root)
            self.assertFalse(bad.exists())

    def test_build_with_pinned_runtime_if_available(self):
        runtime=ROOT/'runtime/python'
        if not runtime.is_dir():self.skipTest('No pinned runtime locally; run acquire_runtime.py first')
        with tempfile.TemporaryDirectory() as td:
            dest=Path(td);a=dest/'a.zip';b=dest/'b.zip';build(runtime,a);build(runtime,b)
            self.assertEqual(a.read_bytes(),b.read_bytes())
            with self.assertRaises(ValueError):build(runtime,a)
            self.assertEqual(a.read_bytes(),b.read_bytes())
            with zipfile.ZipFile(a) as z:
                self.assertTrue(all(i.compress_type==zipfile.ZIP_DEFLATED for i in z.infolist()))
                prefix='AutoHotkey Map/'
                self.assertEqual(z.read(prefix+'README.md'),(ROOT/'build/portable-README.md').read_bytes())
                self.assertNotEqual(z.read(prefix+'README.md'),(ROOT/'README.md').read_bytes())
                actual_docs={n.removeprefix(prefix) for n in z.namelist() if n.startswith(prefix+'docs/')}
                expected_docs={'docs/'+n+'.md' for n in ('getting-started','user-guide','ahk-compatibility','backup-and-recovery','tips-and-tricks','troubleshooting')}
                expected_docs.update({
                    'docs/images/01-map-overview.png',
                    'docs/images/02-home.png',
                    'docs/images/03-hotkey-editor.png',
                    'docs/images/04-layers-outputs.png',
                    'docs/images/05-hardware.png',
                    'docs/images/06-snapshots.png',
                    'docs/images/07-project-settings.png',
                    'docs/images/08-snippets.png',
                    'docs/images/09-layer-manager.png',
                    'docs/images/10-source-import.png',
                })
                self.assertEqual(actual_docs,expected_docs)
                self.assertFalse(any(n.startswith(prefix+'build/') for n in z.namelist()))
                for name in expected_docs:
                    self.assertEqual(z.read(prefix+name),(ROOT/name).read_bytes())

if __name__=='__main__':unittest.main(verbosity=2)
