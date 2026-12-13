# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
#
# Initial CMake cache for building FOSSberg Terminal from the prepared tree:
#
#   cmake -C flags.cmake -S build/src/fincept-qt -B build/out
#
# Only options whose upstream default FOSSberg changes are listed here.

# Upstream downloads a prebuilt yt-dlp executable at configure time (Freedom
# Policy, rule 2). Without it, the video player looks for yt-dlp on PATH
# (VideoPlayerWidget.cpp). A yt-dlp built from source can still be bundled
# with -DFINCEPT_YTDLP_EXE=/path/to/yt-dlp.
set(FINCEPT_DOWNLOAD_YTDLP OFF CACHE BOOL "FOSSberg: never download a prebuilt yt-dlp")
