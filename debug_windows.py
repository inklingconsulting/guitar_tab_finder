"""Quick diagnostic: prints all visible Chrome window titles."""
import win32gui

titles = []

def callback(hwnd, _):
    if win32gui.IsWindowVisible(hwnd):
        title = win32gui.GetWindowText(hwnd)
        if title and ("Chrome" in title or "YouTube" in title or "Music" in title):
            titles.append(title)

win32gui.EnumWindows(callback, None)

if titles:
    print("Matching windows found:")
    for t in titles:
        print(f"  [{t}]")
else:
    print("No Chrome/YouTube/Music windows found.")
    print("\nAll visible windows with non-empty titles:")
    all_titles = []
    def callback2(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            t = win32gui.GetWindowText(hwnd)
            if t:
                all_titles.append(t)
    win32gui.EnumWindows(callback2, None)
    for t in all_titles[:30]:
        print(f"  [{t}]")
