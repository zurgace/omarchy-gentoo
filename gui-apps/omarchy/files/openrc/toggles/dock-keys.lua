-- omarchy-gentoo: upstream's keys for the dock, on with it (Install > Extras).
-- Without the dock, minimized windows would have nowhere to come back from.
o.bind("SUPER + M", "Minimize window to the dock", "omarchy-hyprland-window-minimize")
o.rebind("SUPER + ALT + SPACE", "Apps", { ipc = "omarchy.dock.apps" })
