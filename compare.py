import os
import re

def strip_cyrillic(text):
    return re.sub(r'[\u0400-\u04FF]+', '', text)

def compare_files(dir1, dir2):
    files1 = set(os.listdir(dir1))
    files2 = set(os.listdir(dir2))

    only_in_dir1 = files1 - files2
    only_in_dir2 = files2 - files1
    common_files = files1 & files2

    print(f"Files only in {dir1}: {only_in_dir1}")
    print(f"Files only in {dir2}: {only_in_dir2}")

    for filename in common_files:
        path1 = os.path.join(dir1, filename)
        path2 = os.path.join(dir2, filename)

        if os.path.isdir(path1) and os.path.isdir(path2):
            compare_files(path1, path2)
            continue
        
        if os.path.isfile(path1) and os.path.isfile(path2):
            with open(path1, 'r', encoding='utf-8', errors='ignore') as f1, \
                 open(path2, 'r', encoding='utf-8', errors='ignore') as f2:
                content1 = strip_cyrillic(f1.read())
                content2 = strip_cyrillic(f2.read())
                
                if content1 != content2:
                    print(f"Differences in file: {filename}")
                    # For large files, let's not print everything
                    if len(content1) < 1000 or len(content2) < 1000:
                        print(f"Content 1: {content1[:500]}...")
                        print(f"Content 2: {content2[:500]}...")
                    else:
                        # Try to find where they differ
                        lines1 = content1.splitlines()
                        lines2 = content2.splitlines()
                        for i, (l1, l2) in enumerate(zip(lines1, lines2)):
                            if l1 != l2:
                                print(f"Difference at line {i+1}:")
                                print(f"  {l1}")
                                print(f"  {l2}")
                                break
                        if len(lines1) != len(lines2):
                            print(f"Line count difference: {len(lines1)} vs {len(lines2)}")

if __name__ == "__main__":
    compare_files('.extract/crosspoint-reader', 'temp_zip')
