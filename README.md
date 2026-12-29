# lshell-macos
* **macOS-style SwayFX dotfiles with custom Waybar, Kitty, and Python-based Spotlight & shell utilities**

## Preview
<img width="1921" height="1080" alt="изображение" src="https://github.com/user-attachments/assets/04ca73e9-6452-42c1-8b21-3c5e28ba06c9" />
<img width="1919" height="1080" alt="изображение" src="https://github.com/user-attachments/assets/cfb854e2-82c1-4b7a-9011-d7b35638d640" />

## Wallpapers
<img width="5120" height="3328" alt="luke-hales-BLkm-JJ_uoU-unsplash" src="https://github.com/user-attachments/assets/2bda580f-5720-496d-9e2c-f43cc508dc5e" />
<img width="8400" height="5600" alt="hassaan-here-IL6u91RSndg-unsplash" src="https://github.com/user-attachments/assets/57ff5da5-566c-4834-80e6-d9f999302990" />



## Components
| Component | Application | Notes |
| :--- | :--- | :--- |
| **Window Manager** | SwayFX | Blur & Radius enabled |
| **Bar** | Waybar | Custom CSS |
| **Terminal** | Kitty | Custom Theme |
| **Launcher** |	Custom | Spotlight Style |
| **Compositor** | Native |	SwayFX handles composition

### Key Bindings

<details>
<summary>Click to view full keybindings list</summary>



| Keybind | Action | Command |
| :--- | :--- | :--- |
| **Applications** | | |
| `Mod` + `s` | Config Settings(Passwords, Wi-Fi, Bluetooth | `kitty python3 $HOME/.config/lshell.py` |
| `Mod` + `Enter` | Open Terminal | `$term (Kitty)` |
| `Mod` + `d` | App Launcher | `python3 $HOME/.config/spotlight.py` |
| `Mod` + `c` | Crypto Monitor | `kitty python3 $HOME/.config/cryptosee.py` |
| `Mod` + `b` | Browser | `firefox` |
| `Mod` + `n` | File Manager | `dolphin` |
| `Mod` + `w` | Wallpaper Manager | `waypaper` |
| `Control-Center` + `power` | Logout Manager | `python3 $HOME/.config/waybar/controlcenter.py` |
| **System** | | |
| `Mod` + `q` | Kill Focused Window | `kill` |
| `Mod` + `Shift` + `c` | Reload Configuration | `reload` |
| `Mod` + `Shift` + `e` | Exit Sway | `swaynag` |
| **Screenshots** | | |
| `Mod` + `Shift` + `s` | Region Screenshot | `grim + slurp` |
| `Print` | Full Screenshot | `grim` |
| **Window Management** | | |
| `Mod` + `Shift` + `Space` | Toggle Floating | `floating toggle` |
| `Mod` + `Shift` + `Minus` | Scratchpad (Move) | `move scratchpad` |
| **Hardware / Media** | | |
| `Vol Up/Down/Mute` | Audio Control | `pactl` |
| `Play/Next/Prev` | Media Control | `playerctl` |


</details>

# Install
## Arch Linux
```bash
cd ~
git clone https://github.com/deploydy/lshell-macos
cd lshell-macos
bash install.sh
```

# System Requirements

* **OS:** Arch Linux (Arch-based)
* **GPU:** Intel, AMD, or Nvidia with native Wayland support
* **RAM:** 2 GB minimum (4 GB recommended)
* **CPU:** Any modern dual-core processor
* **Storage:** 32 GB or more for comfortable system use

# Once installed, do this
Press Win + S and select the panel position and your city.
