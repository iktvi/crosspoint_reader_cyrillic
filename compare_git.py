import os
import re
import subprocess

def strip_cyrillic(text):
    return re.sub(r'[\u0400-\u04FF]+', '', text)

def get_git_content(path):
    try:
        result = subprocess.run(['git', 'show', f'HEAD:{path}'], capture_output=True, text=True, check=True)
        return result.stdout
    except subprocess.CalledProcessError:
        return None

def safe_print(text):
    print(text.encode('ascii', 'replace').decode('ascii'))

def compare():
    mapping = {
        "README.md": "crosspoint_reader/README.md",
        "__init__.py": "crosspoint_reader/__init__.py",
        "config.py": "crosspoint_reader/config.py",
        "driver.py": "crosspoint_reader/driver.py",
        "log.py": "crosspoint_reader/log.py",
        "metadata_cache.py": "crosspoint_reader/metadata_cache.py",
        "optimizer.py": "crosspoint_reader/optimizer.py",
        "summary.py": "crosspoint_reader/summary.py",
        "textsplit.py": "crosspoint_reader/textsplit.py",
        "ws_client.py": "crosspoint_reader/ws_client.py",
    }

    current_dir = ".extract/crosspoint-reader"

    for current_file, git_path in mapping.items():
        current_path = os.path.join(current_dir, current_file)
        
        if not os.path.exists(current_path):
            print(f"File missing in current project: {current_file}")
            continue

        original_content = get_git_content(git_path)
        if original_content is None:
            print(f"Could not get original content for {git_path}")
            continue

        with open(current_path, 'r', encoding='utf-8', errors='ignore') as f:
            current_content = f.read()

        stripped_original = strip_cyrillic(original_content)
        stripped_current = strip_cyrillic(current_content)

        if stripped_original != stripped_current:
            print(f"--- Differences in {current_file} ---")
            orig_lines = stripped_original.splitlines()
            curr_lines = stripped_current.splitlines()
            
            max_lines = max(len(orig_lines), len(curr_lines))
            for i in range(max_lines):
                o_line = orig_lines[i] if i < len(orig_lines) else "[EOF]"
                c_line = curr_lines[i] if i < len(curr_lines) else "[EOF]"
                
                if o_line != c_line:
                    print(f"Line {i+1}:")
                    safe_print(f"  Original: {o_line}")
                    safe_print(f"  Current:  {c_line}")
            print()

if __name__ == "__main__":
    compare()
