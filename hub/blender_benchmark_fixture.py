"""Fixed original Blender scene; execute only through reviewed Blender 5.3 runtime."""
import bpy
import json
import math
from pathlib import Path
import sys
import time

def main():
    assert tuple(bpy.app.version[:2])==(5,3),"Blender 5.3 required"
    args=sys.argv[sys.argv.index("--")+1:]
    assert len(args)==1
    output=Path(args[0])
    assert output.name=="render.png" and output.is_absolute() and not output.exists()
    start=time.perf_counter()
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene=bpy.context.scene
    mat=bpy.data.materials.new("Apex original benchmark")
    mat.diffuse_color=(0.16,0.32,0.62,1)
    for i in range(16):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,radius=.42,
            location=((i%4-1.5)*1.15,(i//4-1.5)*1.15,.5))
        obj=bpy.context.object;obj.data.materials.append(mat)
    bpy.ops.mesh.primitive_plane_add(size=12)
    floor=bpy.context.object
    for name,kind,loc,power in (("key","AREA",(2,-3,6),850),("fill","AREA",(-4,2,4),500)):
        light=bpy.data.lights.new(name,kind);light.energy=power;light.shape="DISK";light.size=4
        ob=bpy.data.objects.new(name,light);scene.collection.objects.link(ob);ob.location=loc
        ob.rotation_euler=(-ob.location).to_track_quat("-Z","Y").to_euler()
    cam=bpy.data.cameras.new("Camera");obj=bpy.data.objects.new("Camera",cam);scene.collection.objects.link(obj)
    obj.location=(7,-9,7);obj.rotation_euler=(-obj.location).to_track_quat("-Z","Y").to_euler();scene.camera=obj
    cam.lens=45
    mesh=[o for o in scene.objects if o.type=="MESH"]
    for ob in mesh:ob.data.calc_loop_triangles()
    triangles=sum(len(ob.data.loop_triangles) for ob in mesh)
    scene.render.engine="CYCLES";scene.cycles.device="CPU";scene.cycles.samples=8
    scene.cycles.use_denoising=False;scene.cycles.seed=42
    scene.render.threads_mode="FIXED";scene.render.threads=2
    scene.render.resolution_x=128;scene.render.resolution_y=128;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG";scene.render.image_settings.color_mode="RGB"
    scene.render.image_settings.color_depth="8";scene.render.filepath=str(output)
    setup=time.perf_counter()-start;start=time.perf_counter()
    bpy.ops.render.render(write_still=True)
    elapsed=time.perf_counter()-start
    print("APEX_BLENDER_BENCHMARK "+json.dumps({"schema":1,"version":list(bpy.app.version),
        "engine":"CYCLES","device":"CPU","mesh_objects":len(mesh),"triangles":triangles,
        "resolution":[128,128],"samples":8,"threads":2,"setup_seconds":setup,"render_seconds":elapsed},allow_nan=False))
if __name__=="__main__":main()
