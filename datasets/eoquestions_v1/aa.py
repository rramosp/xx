import importlib.util
import sys

name = 'geostars' # <--- Replace with your package name
spec = importlib.util.find_spec(name)

if spec is None:
    print(f"❌ Python cannot find {name} at all.")
else:
    print(f"✅ Spec found!")
    print(f"Origin: {spec.origin}")
    print(f"Submodule Search Locations: {spec.submodule_search_locations}")
    print(f"Has Loader: {spec.loader is not None}")
