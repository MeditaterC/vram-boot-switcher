// SPDX-License-Identifier: GPL-2.0-only
// Test-only ACPI device for a diskless QEMU guest. No operation regions.
DefinitionBlock ("", "SSDT", 2, "TEST", "PX13MOCK", 1)
{
    Scope (\_SB)
    {
        Device (ATKD)
        {
            Name (_HID, "PNP0C14")
            Name (_UID, "ATK")
            // {97845ED0-4E6D-11DE-8A39-0800200C9A66}, "NB", 1 instance, method.
            Name (_WDG, Buffer (20) {
                0xD0,0x5E,0x84,0x97,0x6D,0x4E,0xDE,0x11,
                0x8A,0x39,0x08,0x00,0x20,0x0C,0x9A,0x66,
                0x4E,0x42,0x01,0x02
            })
            Name (FTYP, Zero)
            Name (READ, Zero)
            Name (SETS, Zero)
            Name (LIVE, One)
            Method (WMNB, 3, Serialized)
            {
                If (LNotEqual (Arg0, Zero)) { Return (Zero) }
                If (LNotEqual (SizeOf (Arg2), 20)) { Return (Zero) }
                CreateDWordField (Arg2, 0, DVIC)
                CreateDWordField (Arg2, 4, VAL1)
                CreateDWordField (Arg2, 8, VAL2)
                CreateDWordField (Arg2, 12, VAL3)
                CreateDWordField (Arg2, 16, VAL4)
                If (LNotEqual (DVIC, 0x000600C4)) { Return (Zero) }
                If (Or (VAL2, Or (VAL3, VAL4))) { Return (Zero) }
                If (LEqual (Arg1, 0x53564544)) {
                    Increment (SETS)
                    // Expect exactly one request and optionally one restore.
                    If (LGreater (SETS, 2)) { Return (Zero) }
                    If (LEqual (FTYP, 10)) {
                        If (LEqual (SETS, One)) { Local0 = One } Else { Local0 = 192 }
                    } Else {
                        If (LEqual (SETS, One)) { Local0 = 192 } Else { Local0 = One }
                    }
                    If (LNotEqual (VAL1, Local0)) { Return (Zero) }
                    If (LEqual (FTYP, 4)) { Return (Zero) }
                    If (LEqual (FTYP, 5)) { Return (Buffer () {1,0,0,0}) }
                    If (LNotEqual (FTYP, 6)) { LIVE = VAL1 }
                    Return (One)
                }
                If (LNotEqual (Arg1, 0x53545344)) { Return (Zero) }
                If (VAL1) { Return (Zero) }
                Increment (READ)
                If (LEqual (FTYP, One)) { Return (Buffer () {10,0,3,0,1,0,0,0,1,0}) }
                If (LEqual (FTYP, 2)) { Return (One) }
                If (LEqual (FTYP, 3)) {
                    Return (Buffer () {10,0,3,0,1,0,0,0,1,0,2,0,4,0,8,0,16,0,32,0,64,0,192,0,192,0})
                }
                If (LOr (LEqual (FTYP, 8), LAnd (LEqual (FTYP, 7), LGreater (READ, One)))) {
                    Return (Buffer () {9,0,3,0,1,0,0,0,1,0,2,0,4,0,8,0,16,0,32,0,64,0,96,0})
                }
                If (LEqual (FTYP, 9)) { LIVE = Zero }
                If (LAnd (LEqual (FTYP, 11), LGreater (READ, One))) { LIVE = 2 }
                If (LOr (LEqual (FTYP, 13), LAnd (LEqual (FTYP, 14), LGreater (READ, One)))) {
                    Local0 = Buffer () {4,0,3,0,1,0,0,0,1,0,8,0,192,0}
                } ElseIf (LEqual (FTYP, 10)) {
                    If (LEqual (READ, One)) { LIVE = 192 }
                    Local0 = Buffer (64) {10,0,3,0,1,0,0,0,1,0,2,0,4,0,8,0,16,0,32,0,64,0,128,0,192,0}
                } Else {
                    Local0 = Buffer () {10,0,3,0,1,0,0,0,1,0,2,0,4,0,8,0,16,0,32,0,64,0,128,0,192,0}
                }
                CreateWordField (Local0, 4, CURR)
                CURR = LIVE
                Return (Local0)
            }
        }
    }
}
