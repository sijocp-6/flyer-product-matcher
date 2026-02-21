"""
Setup verification script for Flyer Product Matching System.
Run this to verify your installation and configuration.
"""
import os
import sys
import json
from pathlib import Path


def check_python_version():
    """Check Python version."""
    print("✓ Checking Python version...")
    version = sys.version_info
    if version.major >= 3 and version.minor >= 8:
        print(f"  ✓ Python {version.major}.{version.minor}.{version.micro} - OK")
        return True
    else:
        print(f"  ✗ Python {version.major}.{version.minor}.{version.micro} - Need 3.8+")
        return False


def check_dependencies():
    """Check required dependencies."""
    print("\n✓ Checking dependencies...")
    required = ['flask', 'openpyxl', 'pytest']
    missing = []
    
    for module in required:
        try:
            __import__(module)
            print(f"  ✓ {module} - installed")
        except ImportError:
            print(f"  ✗ {module} - MISSING")
            missing.append(module)
    
    if missing:
        print(f"\n  Run: pip install {' '.join(missing)}")
        return False
    return True


def check_config():
    """Check configuration file."""
    print("\n✓ Checking configuration...")
    config_path = Path('config/categories.json')
    
    if not config_path.exists():
        print("  ✗ config/categories.json - NOT FOUND")
        return False
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        print("  ✓ config/categories.json - valid JSON")
        
        # Check required keys
        required_keys = ['SOURCE_FOLDERS', 'VALID_EXTS', 'EXT_PRIORITY']
        for key in required_keys:
            if key in config:
                print(f"  ✓ {key} - present")
            else:
                print(f"  ✗ {key} - MISSING")
                return False
        
        # Check if paths exist
        print("\n  Checking SOURCE_FOLDERS paths:")
        source_folders = config.get('SOURCE_FOLDERS', {})
        all_exist = True
        
        for category, paths in source_folders.items():
            print(f"\n  Category: {category}")
            for path in paths:
                if os.path.exists(path):
                    print(f"    ✓ {path} - exists")
                else:
                    print(f"    ✗ {path} - NOT FOUND")
                    all_exist = False
        
        if not all_exist:
            print("\n  ⚠ WARNING: Some source folders don't exist. Update config/categories.json")
        
        return True
        
    except json.JSONDecodeError as e:
        print(f"  ✗ config/categories.json - Invalid JSON: {e}")
        return False
    except Exception as e:
        print(f"  ✗ Error reading config: {e}")
        return False


def check_directories():
    """Check required directories."""
    print("\n✓ Checking directories...")
    required_dirs = [
        'uploads',
        'OUTPUT',
        'templates',
        'config'
    ]
    
    all_exist = True
    for dir_name in required_dirs:
        if os.path.isdir(dir_name):
            print(f"  ✓ {dir_name}/ - exists")
        else:
            print(f"  ✗ {dir_name}/ - MISSING")
            all_exist = False
    
    return all_exist


def check_modules():
    """Check all Python modules."""
    print("\n✓ Checking Python modules...")
    modules = [
        'normalization',
        'indexing',
        'matching',
        'manifest',
        'copying',
        'excel_handler',
        'indesign_output',
        'app'
    ]
    
    all_ok = True
    for module_name in modules:
        try:
            __import__(module_name)
            print(f"  ✓ {module_name}.py - OK")
        except ImportError as e:
            print(f"  ✗ {module_name}.py - Error: {e}")
            all_ok = False
        except Exception as e:
            print(f"  ⚠ {module_name}.py - Warning: {e}")
    
    return all_ok


def check_templates():
    """Check template files."""
    print("\n✓ Checking templates...")
    required_templates = [
        'templates/base.html',
        'templates/upload.html',
        'templates/mapping.html',
        'templates/results.html'
    ]
    
    all_exist = True
    for template in required_templates:
        if os.path.exists(template):
            print(f"  ✓ {template} - exists")
        else:
            print(f"  ✗ {template} - MISSING")
            all_exist = False
    
    return all_exist


def main():
    """Run all checks."""
    print("=" * 60)
    print("FLYER PRODUCT MATCHING SYSTEM - SETUP VERIFICATION")
    print("=" * 60)
    
    checks = [
        ("Python Version", check_python_version),
        ("Dependencies", check_dependencies),
        ("Configuration", check_config),
        ("Directories", check_directories),
        ("Python Modules", check_modules),
        ("Templates", check_templates)
    ]
    
    results = {}
    for name, check_func in checks:
        try:
            results[name] = check_func()
        except Exception as e:
            print(f"\n  ✗ {name} check failed: {e}")
            results[name] = False
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    all_passed = True
    for name, result in results.items():
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status} - {name}")
        if not result:
            all_passed = False
    
    print("=" * 60)
    
    if all_passed:
        print("\n✓ All checks passed! You can run: python app.py")
        print("  Then open http://localhost:5000 in your browser")
    else:
        print("\n✗ Some checks failed. Please fix the issues above.")
        print("  See README.md for detailed setup instructions")
    
    print("\n")
    return 0 if all_passed else 1


if __name__ == '__main__':
    sys.exit(main())
