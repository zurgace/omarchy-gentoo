-- Compositor config for the SDDM greeter: Omarchy's minimal one, without
-- Hyprland's first-run news and donation prompts for the sddm user, logging to
-- stdout (see /usr/libexec/omarchy-openrc/sddm-compositor).
dofile("/usr/share/sddm/hyprland.lua")

hl.config({
  ecosystem = {
    no_update_news = true,
    no_donation_nag = true,
  },

  debug = {
    enable_stdout_logs = true,
  },

  -- The login screen is a native Wayland client; no need to start Xwayland.
  xwayland = {
    enabled = false,
  },
})
