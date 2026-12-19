"""Build the redistributable from an allowlist, never from a running work folder."""
import hashlib, json, re, sys, zipfile
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]
dist=Path(sys.argv[1])
dependencies=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else root
nodes=dependencies/'ComfyUI/ComfyUI/custom_nodes'
studio=root
prefix='video/ComfyUI/custom_nodes/'
asset=prefix+'ComfyUI-ContinuityStudio/'
w=dist/'payload.zip'
def add(file,name):
    assert file.is_file() and not file.is_symlink() and name not in z.namelist(),name
    data=file.read_bytes()
    if name.startswith(asset) and file.suffix in ('.json','.py','.js','.md','.mjs','.txt','.html','.css'):
        s=data.decode('utf-8-sig')
        if '/engines_image/' in name or '/engines/' in name:
            obj=json.loads(s)
            obj.pop('owner_statement',None)
            lic=obj.get('licence',{})
            if not isinstance(lic,dict):lic={}
            if re.search(r'owner|the filmmaker|authorization|HF_TOKEN',str(lic.get('note','')),re.I):
                lic['note']='Review the source terms for your own use. No authorization is provided by this installer.'
            if 'obligations' in lic:
                lic['obligations']=[v if 'request email' not in v else 'Obtain your own applicable authorization.' for v in lic['obligations']]
            if 'remote' in obj and isinstance(obj['remote'],dict):
                obj['remote'].update(default_url='http://127.0.0.1:18189',needs='Studio image service and Ideogram files in Model Center.')
            s=json.dumps(obj,ensure_ascii=False,indent=2)
        if re.search(r'hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_]{25,}|"owner_statement"|[A-Za-z]:[\\/]+Users[\\/]+',s,re.I):
            raise ValueError('Check private content in '+name)
        data=s.encode()
    z.writestr(name,data)
def tree(folder,where,extensions):
    for p in sorted(folder.rglob('*')):
        if p.is_file() and p.suffix.lower() in extensions and not any(n.startswith('.') or n=='__pycache__' for n in p.relative_to(folder).parts):
            add(p,where+p.relative_to(folder).as_posix())
with zipfile.ZipFile(w,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
    for pattern in ('cs_*.py','nodes.py','__init__.py','gpu_lane.py','NOTICE','LICENSE'):
        for p in studio.glob(pattern): add(p,asset+p.name)
    for folder in ('ads','vendor/screenplay_tools','director','templates','engines','engines_image','web'):
        tree(studio/folder,asset+folder+'/',{'.py','.md','.json','.js','.mjs','.css','.html','.txt'})
    add(studio/'ads/vendor/depth_anything_3/LICENSE',asset+'ads/vendor/depth_anything_3/LICENSE')
    add(studio/'vendor/__init__.py',asset+'vendor/__init__.py')
    add(studio/'vendor/screenplay_tools/LICENSE',asset+'vendor/screenplay_tools/LICENSE')
    add(studio/'ads/tidelands/coast.glsl',asset+'ads/tidelands/coast.glsl')
    tide=nodes/'ComfyUI-ContinuityStudio/vendor/tidegl313'
    tree(tide,asset+'vendor/tidegl313/',{'.py','.txt'})
    for lib in ('moderngl/mgl.cp313-win_amd64.pyd','glcontext/wgl.cp313-win_amd64.pyd',
                'moderngl-5.13.0.dist-info/licenses/LICENSE','glcontext-3.2.0.dist-info/licenses/LICENSE'):
        add(tide/lib,asset+'vendor/tidegl313/'+lib)
    tree(studio/'audio_runners',asset+'audio_runners/',{'.py'})
    for folder in ('ComfyUI-piFlow','ComfyUI-Spark-H3'):
        node=nodes/folder
        for p in sorted(node.glob('*.py')):
            if p.name not in ('install.py','convert_larryvrh_lora_comfyui.py','kernel_builder.py','package_manager.py'):add(p,prefix+folder+'/'+p.name)
        for sub in ('modules','h3_sparse_attention','web'):
            tree(node/sub,prefix+folder+'/'+sub+'/',{'.py','.js'})
        add(node/'LICENSE',prefix+folder+'/LICENSE')
    spark=nodes/'ComfyUI-Spark-H3'
    add(spark/'spark_h3_build.json',prefix+spark.name+'/spark_h3_build.json')
    add(next((spark/'wheelhouse').glob('spark_h3_kitchen-0.2.37+*win_amd64.whl')),'spark.whl')
    python=dependencies/'ComfyUI/python_embeded'
    tree(python/'include','video/python_embeded/include/',{'.h'})
    for f in ('python3.lib','python313.lib'):add(python/'libs'/f,'video/python_embeded/libs/'+f)
    add(python/'LICENSE.txt','Licenses/CPython.txt')
    promptor=dependencies/'h3_promptor/ComfyUI-MiniMax-H3-Promptor'
    tree(promptor/'templates','Promptor/templates/',{'.txt'})
    add(promptor/'LICENSE','Promptor/LICENSE')
    desktop=dist/'Desktop'
    for f in ('AI Director Studio.dll','AI Director Studio.exe','AI Director Studio.deps.json','AI Director Studio.runtimeconfig.json','Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','runtimes/win-x64/native/WebView2Loader.dll'):
        add(desktop/f,'Desktop/'+f)
    for name in z.namelist():
        if name.startswith(asset+'web/ads/'):
            z.writestr('Desktop/Studio/'+name.split('/web/ads/')[1],z.read(name))
    for f in ('LICENSE.txt','NOTICE.txt'):
        add(dependencies/'StudioChecks/nuget/microsoft.web.webview2/1.0.4402.50'/f,'Licenses/WebView2-'+f)
    add(here/'packages.lock','Licenses/packages.lock')
    add(here/'Getting started.txt','Getting started.txt')
    print(len(z.namelist()),'payload files')
(dist/'payload.sha256').write_text(hashlib.sha256(w.read_bytes()).hexdigest(),encoding='ascii')
