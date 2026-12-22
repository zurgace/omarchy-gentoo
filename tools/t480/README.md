# Don't run these

These are the one-time scripts that built the author's ThinkPad T480, step by
step, kept as a record of what was changed and why. They assume that one
machine: its disks, its kernels, its packages. Phase 5, for example, removes
every kernel but two named ones; phases 20 to 22 and `live-encrypt.sh`
re-encrypt its disk.

To install Omarchy on your own machine, use [`install.sh`](../../install.sh);
the [README](../../README.md) walks you through it.

(Not even on the T480: an old phase redoes that day's cleanup against today's
system. Their output is in `tools/logs/`, which git ignores.)
