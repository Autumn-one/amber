import sys
import os

# 添加当前目录到 sys.path
current_dir = os.getcwd()
sys.path.append(current_dir)

try:
    from helper import espanso
    print("尝试获取 Triggers...")
    triggers = espanso.get_all_triggers()
    print(f"成功获取到 {len(triggers)} 个 Triggers")
    if len(triggers) > 0:
        print(f"第一个 Trigger: {triggers[0]['trigger']}")
except Exception as e:
    print(f"出错: {e}")
    import traceback
    traceback.print_exc()
