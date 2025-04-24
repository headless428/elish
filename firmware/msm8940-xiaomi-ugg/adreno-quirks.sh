# Various GPU workarounds for Adreno 308 and 505

# The gl backend is dead now. Change to use ngl instead. 
# (Use cairo if ngl is also broken then)
# (My lord, times have changed:)
export GSK_RENDERER=ngl
