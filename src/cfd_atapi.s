; Timing for an optical unit. The addresses are read from the card, this one
; was measured: 720ns is the slowest the Gayle interface offers and the only
; setting the drive we have was tested at.
; The card declares 16-bit I/O without 8-bit support: even registers answer at
; their own offset, odd ones through the +$10000 window addressed by the EVEN
; offset below them. Measured on the drive: byte 0x174 reads 0x14 and the lane
; at 0x174 reads 0x175 = 0xEB, the ATAPI signature.

; Addresses now come from the card's own CIS, so the row is down to the one
; thing the card does not tell us: how slow the host bus has to be.
OW_Timing	= 0
OW_Sizeof	= 2

OPT_CISMAX	= 512			;tuples are not chased past this byte
OPT_LOOKS	= 64			;looks at a phase that says it is done
					;before the data is in, reset by progress

; d1 = CIS byte offset; d0 = the byte. Attribute memory answers every other
; host byte, so a logical offset doubles.
_OptCisByte:
	move.l	a0,-(sp)
	move.l	CFU_AttrPtr(a3),a0
	add.l	d1,a0
	add.l	d1,a0
	moveq.l	#0,d0
	move.b	(a0),d0
	move.l	(sp)+,a0
	rts

; d4 = offset; d0 = the byte there. d1 is left alone for the tuple walk.
_OptCisByteAt:
	move.l	d1,-(sp)
	move.l	d4,d1
	bsr	_OptCisByte
	move.l	(sp)+,d1
	rts

; d4 = cursor, d5 = limit; d0 = the byte with d4 advanced, or -1 past the end.
_OptCisTake:
	cmp.l	d5,d4
	bhs.s	_oct_end
	move.l	d1,-(sp)
	move.l	d4,d1
	bsr	_OptCisByte
	move.l	(sp)+,d1
	addq.l	#1,d4
	rts
_oct_end:
	moveq.l	#-1,d0
	rts

; d0 = a two-bit size code; d0 = how many bytes it stands for.
_OptCisSize:
	cmp.l	#3,d0
	bne.s	_ocz_out
	moveq.l	#4,d0			;the codes are 0, 1, 2 and 4 bytes
_ocz_out:
	rts

; d0 = byte count (0..4); d0 = the little-endian value, or -1 past the end.
_OptCisValue:
	movem.l	d1-d3,-(sp)
	move.l	d0,d2			;bytes still to read
	moveq.l	#0,d3			;assembled value
	moveq.l	#0,d1			;shift for the next byte
	tst.l	d2
	beq.s	_ocv_done		;a zero-byte field is simply absent
_ocv_byte:
	bsr	_OptCisTake
	tst.l	d0
	bmi.s	_ocv_out
	lsl.l	d1,d0			;least significant byte comes first
	or.l	d0,d3
	addq.l	#8,d1
	subq.l	#1,d2
	bne.s	_ocv_byte
_ocv_done:
	move.l	d3,d0
_ocv_out:
	movem.l	(sp)+,d1-d3
	rts

; Skip one power description: a selection byte, then one value per set bit,
; each value continuing while its high bit is set.
_OptCisSkipPow:
	movem.l	d2-d3,-(sp)
	bsr	_OptCisTake
	tst.l	d0
	bmi.s	_ocp_out
	move.l	d0,d3			;parameter selection
	moveq.l	#7,d2
_ocp_bit:
	btst	d2,d3
	beq.s	_ocp_next
_ocp_ext:
	bsr	_OptCisTake
	tst.l	d0
	bmi.s	_ocp_out
	btst	#7,d0
	bne.s	_ocp_ext
_ocp_next:
	dbf	d2,_ocp_bit
	moveq.l	#0,d0
_ocp_out:
	movem.l	(sp)+,d2-d3
	rts

; Skip the timing description: three scale fields, each present one followed
; by a value that continues while its high bit is set.
_OptCisSkipTime:
	movem.l	d2-d3,-(sp)
	bsr	_OptCisTake
	tst.l	d0
	bmi.s	_ocs_out
	move.l	d0,d3
	move.l	d3,d2
	and.l	#3,d2
	cmp.l	#3,d2
	beq.s	_ocs_ready
	bsr	_OptCisSkipVal
	tst.l	d0
	bmi.s	_ocs_out
_ocs_ready:
	move.l	d3,d2
	lsr.l	#2,d2
	and.l	#7,d2
	cmp.l	#7,d2
	beq.s	_ocs_resv
	bsr	_OptCisSkipVal
	tst.l	d0
	bmi.s	_ocs_out
_ocs_resv:
	move.l	d3,d2
	lsr.l	#5,d2
	and.l	#7,d2
	cmp.l	#7,d2
	beq.s	_ocs_ok
	bsr	_OptCisSkipVal
	tst.l	d0
	bmi.s	_ocs_out
_ocs_ok:
	moveq.l	#0,d0
_ocs_out:
	movem.l	(sp)+,d2-d3
	rts

_OptCisSkipVal:
	bsr	_OptCisTake
	tst.l	d0
	bmi.s	_ocw_out
	btst	#7,d0
	bne.s	_OptCisSkipVal
	moveq.l	#0,d0
_ocw_out:
	rts

; Walk the CIS to its END tuple, keeping the configuration register base and
; the addresses of the first entry we can drive. Tuples may sit anywhere in the chain; only
; the length bytes are trusted, and only as far as OPT_CISMAX.
; Out: d0 = 1 when the chain ended properly, 0 when it is malformed.
_OptWalkCIS:
	movem.l	d1-d7/a0-a2,-(sp)
	clr.w	CFU_OptCfgBase(a3)
	clr.w	CFU_OptIoBase(a3)
	clr.w	CFU_OptCtlBase(a3)
	clr.b	CFU_OptCfgIndex(a3)	;nothing here may survive the last card
	clr.b	CFU_OptIface(a3)
	clr.b	CFU_OptOddLane(a3)
	clr.b	CFU_OptCfgLast(a3)
	clr.b	CFU_OptAtaDisk(a3)
	moveq.l	#0,d1
_owc_tuple:
	cmp.l	#OPT_CISMAX,d1
	bhs.w	_owc_bad		;no END within reach
	bsr	_OptCisByte
	cmp.b	#$ff,d0
	beq.w	_owc_done
	tst.b	d0
	beq.w	_owc_bad		;attribute memory has not come up
	move.l	d0,d7			;d7 = tuple code
	addq.l	#1,d1
	cmp.l	#OPT_CISMAX,d1
	bhs.w	_owc_bad
	bsr	_OptCisByte
	cmp.b	#$ff,d0
	beq.w	_owc_bad		;a link byte of $ff is not a length
	move.l	d0,d6			;d6 = data length
	addq.l	#1,d1			;d1 = first data byte
	move.l	d1,d5
	add.l	d6,d5			;d5 = next tuple
	cmp.l	#OPT_CISMAX,d5
	bhi.w	_owc_bad
	cmp.w	#CISTPL_CONFIG,d7
	beq.w	_owc_config
	cmp.w	#CISTPL_CFTABLE,d7
	beq.w	_owc_cftable
	cmp.w	#CISTPL_FUNCID,d7
	beq.w	_owc_funcid
	cmp.w	#$22,d7			;CISTPL_FUNCE, the function extension
	beq.w	_owc_funce
_owc_next:
	move.l	d5,d1
	bra.w	_owc_tuple

;-- CONFIG: TPCC_SZ, TPCC_LAST, then the register base, little endian
_owc_config:
	tst.w	CFU_OptCfgBase(a3)
	bne.w	_owc_next
	cmp.w	#4,d6
	blo.w	_owc_bad
	bsr	_OptCisByte		;d1 still addresses TPCC_SZ
	move.l	d0,d3
	and.l	#3,d3			;TPCC_RADR is RASZ+1 bytes
	move.l	d0,d2
	lsr.l	#2,d2
	and.l	#$0f,d2			;TPCC_RMSK is RMSZ+1 bytes
	move.l	d3,d0
	add.l	d2,d0
	addq.l	#4,d0			;the two headers and both fields
	cmp.l	d6,d0
	bhi.w	_owc_bad		;the tuple cannot hold what it declares
	addq.l	#1,d3
	move.l	d1,d4
	addq.l	#1,d4
	bsr	_OptCisByteAt		;TPCC_LAST
	move.b	d0,CFU_OptCfgLast(a3)
	addq.l	#1,d4			;past TPCC_SZ and TPCC_LAST
	moveq.l	#0,d2			;assembled base
	moveq.l	#0,d0			;shift
_owc_radr:
	move.l	d4,d1
	movem.l	d0/d2-d3,-(sp)
	bsr	_OptCisByte
	move.l	d0,d1
	movem.l	(sp)+,d0/d2-d3
	lsl.l	d0,d1
	or.l	d1,d2
	addq.l	#1,d4
	addq.l	#8,d0
	subq.l	#1,d3
	bne.s	_owc_radr
	cmp.l	#$ffff,d2
	bhi.w	_owc_bad		;we cannot map a base that wide
	move.l	d4,d1			;d4 now addresses TPCC_RMSK
	bsr	_OptCisByte
	btst	#0,d0
	beq.w	_owc_bad		;no configuration option register to write
	move.w	d2,CFU_OptCfgBase(a3)
	bra.w	_owc_next
;-- CFTABLE_ENTRY: the fields before the I/O descriptor are variable length,
;   so they have to be decoded rather than counted. An entry we cannot drive
;   is skipped, not fatal: other entries describe wiring meant for other hosts.
_owc_cftable:
	tst.w	CFU_OptIoBase(a3)
	beq.s	_owc_cfparse
	tst.w	CFU_OptCtlBase(a3)
	bne.w	_owc_next		;the first entry we can drive wins, and it
_owc_cfparse:				;has to have given us both halves
	clr.w	CFU_OptIoBase(a3)	;half an entry is worth nothing, and the
	clr.w	CFU_OptCtlBase(a3)	;next one must not inherit it
	tst.w	CFU_OptCfgBase(a3)
	beq.w	_owc_skip		;no CONFIG yet: nothing bounds the index,
					;and entries may precede it in the chain
	move.l	d1,d4			;d4 = cursor inside the tuple
	bsr	_OptCisTake
	tst.l	d0
	bmi.w	_owc_bad
	move.l	d0,d3
	and.l	#$3f,d3
	cmp.b	CFU_OptCfgLast(a3),d3
	bhi.w	_owc_skip		;an index the card says it does not have
	move.b	d3,CFU_OptCfgIndex(a3)	;configuration index, for the COR write
	move.l	d0,d2			;keep DEFAULT while reading the interface
	btst	#7,d0
	beq.s	_owc_ifdefault
	bsr	_OptCisTake
	tst.l	d0
	bmi.w	_owc_bad
	and.l	#$0f,d0
	cmp.b	#1,d0
	seq	d0			;nonzero for the I/O interface
	bra.s	_owc_ifsave
_owc_ifdefault:
	moveq.l	#0,d0			;new default without TPCE_IF means memory
	btst	#6,d2
	bne.s	_owc_ifsave
	move.b	CFU_OptIface(a3),d0
_owc_ifsave:
	btst	#6,d2			;only DEFAULT entries change inheritance
	beq.s	_owc_iface
	move.b	d0,CFU_OptIface(a3)
_owc_iface:
	tst.b	d0
	beq.w	_owc_skip		;not the I/O interface we drive
_owc_fs:
	bsr	_OptCisTake
	tst.l	d0
	bmi.w	_owc_bad
	move.l	d0,d3			;d3 = feature selection
	move.l	d3,d2
	and.l	#3,d2			;power description structures
	beq.s	_owc_timing
_owc_pow:
	bsr	_OptCisSkipPow
	tst.l	d0
	bmi.w	_owc_bad
	subq.l	#1,d2
	bne.s	_owc_pow
_owc_timing:
	btst	#2,d3
	beq.s	_owc_io
	bsr	_OptCisSkipTime
	tst.l	d0
	bmi.w	_owc_bad
_owc_io:
	btst	#3,d3
	beq.w	_owc_skip		;no I/O space: not a taskfile entry
	bsr	_OptCisTake
	tst.l	d0
	bmi.w	_owc_bad
	move.l	d0,d2			;d2 = TPCE_IO
	btst	#6,d2
	beq.w	_owc_skip		;the data port is read as words, so 16 bits
					;are what the transport needs
	st	CFU_OptOddLane(a3)	;without 8-bit support an odd register only
	btst	#5,d2			;answers through the window; a card that has
	beq.s	_owc_lane		;it lets us address the register itself
	clr.b	CFU_OptOddLane(a3)
_owc_lane:
	btst	#7,d2
	beq.w	_owc_skip		;without ranges there is nothing to bind
	bsr	_OptCisTake
	tst.l	d0
	bmi.w	_owc_bad
	move.l	d0,d2			;d2 = range descriptor
	move.l	d2,d1
	and.l	#$0f,d1
	addq.l	#1,d1
	move.l	d1,-(sp)		;ranges to read
_owc_range:
	move.l	d2,d0
	lsr.l	#4,d0
	and.l	#3,d0
	bsr	_OptCisSize
	bsr	_OptCisValue		;range address
	tst.l	d0
	bmi.s	_owc_rbad
	move.l	d0,-(sp)
	move.l	d2,d0
	lsr.l	#6,d0
	and.l	#3,d0
	bsr	_OptCisSize
	bsr	_OptCisValue		;range length, one less than the count
	move.l	(sp)+,d1
	tst.l	d0
	bmi.s	_owc_rbad
	cmp.l	#7,d0
	blo.s	_owc_rctl		;shorter than a taskfile
	tst.w	CFU_OptIoBase(a3)
	bne.s	_owc_rnext		;the first wide range is the taskfile
	move.w	d1,CFU_OptIoBase(a3)
	bra.s	_owc_rnext
_owc_rctl:
	cmp.l	#1,d0
	bne.s	_owc_rnext		;device control is two registers, no more
	tst.w	CFU_OptCtlBase(a3)
	bne.s	_owc_rnext
	move.w	d1,CFU_OptCtlBase(a3)
_owc_rnext:
	move.l	(sp),d1
	subq.l	#1,d1
	move.l	d1,(sp)
	bne.s	_owc_range
	addq.l	#4,sp
	tst.w	CFU_OptIoBase(a3)
	beq.s	_owc_skip
	tst.w	CFU_OptCtlBase(a3)
	beq.s	_owc_skip
	bra.w	_owc_next		;bound: this entry describes our wiring
_owc_rbad:
	addq.l	#4,sp
	bra.w	_owc_bad
_owc_skip:
	clr.w	CFU_OptIoBase(a3)	;a partial match binds nothing
	clr.w	CFU_OptCtlBase(a3)
	bra.w	_owc_next

;-- a card announcing a fixed disk over IDE is an ATA card, and the tools say
;   so rather than weighing it against wiring it was never offering
_owc_funcid:
	tst.w	d6
	beq.w	_owc_next
	bsr	_OptCisByte		;d1 addresses the function code
	cmp.b	#4,d0
	bne.w	_owc_next
	bset	#0,CFU_OptAtaDisk(a3)
	bra.w	_owc_next
_owc_funce:
	cmp.w	#2,d6
	blo.w	_owc_next
	bsr	_OptCisByte
	cmp.b	#1,d0			;TPLFE_TYPE 1 = disk interface
	bne.w	_owc_next
	move.l	d1,d4
	addq.l	#1,d4
	bsr	_OptCisByteAt
	cmp.b	#1,d0			;interface 1 = IDE
	bne.w	_owc_next
	bset	#1,CFU_OptAtaDisk(a3)
	bra.w	_owc_next

_owc_done:
	moveq.l	#1,d0
	bra.s	_owc_out
_owc_bad:
	clr.w	CFU_OptCfgBase(a3)	;nothing here can be trusted
	clr.w	CFU_OptIoBase(a3)
	clr.w	CFU_OptCtlBase(a3)
	moveq.l	#0,d0
_owc_out:
	movem.l	(sp)+,d1-d7/a0-a2
	rts

; Decide what this card is. No card register is written on this path.
; Out: d0 = 0 not ours, so the ATA gate decides; 1 wiring we drive and ATAPI
;      is switched on; -1 wiring we drive but ATAPI is off, which releases the
;      card with no optical register written so another driver can own it.
_OptMatchCIS:
	movem.l	d1-d2/a0-a1,-(sp)
	bsr	_OptTakePending		;keep the unit's view of the setting current
	clr.l	CFU_OptWiring(a3)
	bsr	_OptWalkCIS
	tst.l	d0
	beq.s	_omc_none		;a chain we cannot parse is not a candidate
	tst.w	CFU_OptCfgBase(a3)
	beq.s	_omc_none
	tst.w	CFU_OptIoBase(a3)
	beq.s	_omc_none
	tst.w	CFU_OptCtlBase(a3)
	beq.s	_omc_none		;nothing to drive: leave it to ATA
	tst.b	CFD_AtapiOn(a4)
	beq.s	_omc_disabled
	lea	_opt_wiring(pc),a1
	move.l	a1,CFU_OptWiring(a3)
	moveq.l	#1,d0
	bra.s	_omc_out
_omc_disabled:
	moveq.l	#-1,d0			;switched off: hand it back, no optical setup
	bra.s	_omc_out
_omc_none:
	moveq.l	#0,d0
_omc_out:
	movem.l	(sp)+,d1-d2/a0-a1
	rts

; One setting, and anything it cannot read exactly leaves ATAPI off: a
; truncated file, a value that is not 0 or 1, a second setting that
; contradicts the first, or nothing at all.
_OptParsePrefs:
	movem.l	d2/a2,-(sp)
	clr.b	CFG_AtapiOn(a5)
	clr.b	CFG_AtapiLegacy(a5)
	clr.w	CFG_AtapiSpeed(a5)
	tst.b	CFG_Trunc(a5)
	bne.w	_opp_out
	lea	CFG_Buf(a5),a0
	moveq.l	#0,d2			;settings seen
_opp_line:
	bsr	_OptSkipSpace
	tst.b	(a0)
	beq.w	_opp_out
	move.l	a0,a2			;line start, for the skip path
	lea	_opt_key(pc),a1
	bsr	_OptKeyMatch
	tst.l	d0
	bne.s	_opp_value
	move.l	a2,a0
	lea	_opt_oldkey(pc),a1
	bsr	_OptKeyMatch
	tst.l	d0
	bne.s	_opp_legacy
	move.l	a2,a0
	lea	_opt_oldlist(pc),a1
	bsr	_OptKeyMatch
	tst.l	d0
	beq.s	_opp_skip
_opp_legacy:
	st	CFG_AtapiLegacy(a5)	;a retired key enables nothing, but saying
	bra.s	_opp_skip		;so beats silence
_opp_value:
	addq.l	#1,d2
	cmp.l	#1,d2
	bne.s	_opp_bad		;a repeated key is a config to fix, even
					;when both lines say the same thing
	bsr	_OptSkipSpace
	cmp.b	#'=',(a0)
	bne.s	_opp_digit
	addq.l	#1,a0
	bsr	_OptSkipSpace
_opp_digit:
	move.b	(a0)+,d0
	cmp.b	#'1',d0
	beq.s	_opp_on
	cmp.b	#'0',d0
	bne.s	_opp_bad
	bra.s	_opp_eol
_opp_on:
	st	CFG_AtapiOn(a5)
_opp_eol:
	bsr	_OptSkipSpace
	move.b	(a0),d0
	beq.s	_opp_skip
	cmp.b	#LF,d0
	beq.s	_opp_skip
	cmp.b	#CR,d0
	bne.s	_opp_bad		;trailing junk is not a setting
_opp_skip:
	move.l	a2,a0
_opp_next:
	move.b	(a0)+,d0
	beq.s	_opp_out
	cmp.b	#LF,d0
	bne.s	_opp_next
	bra.w	_opp_line
_opp_bad:
	clr.b	CFG_AtapiOn(a5)
_opp_out:
	movem.l	(sp)+,d2/a2
	rts
_opt_key:
	dc.b	"ATAPI",0
_opt_oldkey:
	dc.b	"ATAPI_PROFILE",0
_opt_oldlist:
	dc.b	"ATAPI_ALLOW",0
	even


; a0 = text, a1 = key; d0 = 1 and a0 past the key when it is followed by a
; separator or by the end of the line, else d0 = 0 and a0 unmoved. A bare key
; has to be recognised here so the parser can reject it as a missing value,
; rather than pass it off as somebody else's setting.
_OptKeyMatch:
	movem.l	d1/a1,-(sp)
	move.l	a0,d1
_okm_char:
	move.b	(a1)+,d0
	beq.s	_okm_sep
	cmp.b	(a0)+,d0
	beq.s	_okm_char
	bra.s	_okm_no
_okm_sep:
	move.b	(a0),d0
	beq.s	_okm_yes		;end of the buffer
	cmp.b	#' ',d0
	beq.s	_okm_yes
	cmp.b	#9,d0
	beq.s	_okm_yes
	cmp.b	#'=',d0
	beq.s	_okm_yes
	cmp.b	#LF,d0
	beq.s	_okm_yes
	cmp.b	#CR,d0
	beq.s	_okm_yes
_okm_no:
	move.l	d1,a0
	moveq.l	#0,d0
	bra.s	_okm_out
_okm_yes:
	moveq.l	#1,d0
_okm_out:
	movem.l	(sp)+,d1/a1
	rts

; Horizontal whitespace only; a trailing '=' must not validate a setting.
_OptSkipSpace:
	move.b	(a0),d0
	cmp.b	#' ',d0
	beq.s	_oss_next
	cmp.b	#9,d0
	bne.s	_oss_out
_oss_next:
	addq.l	#1,a0
	bra.s	_OptSkipSpace
_oss_out:
	rts

; ATAPI_SPEED; HANDLER_ATAPI, DOSTYPE_ATAPI and the other per-filesystem keys
; come from the binding table, ATAPI being one of its names.
_OptSpeedPrefs:
	lea	_opt_speedkey(pc),a1
	bsr	_cfgKey
	beq.s	_osp_out
	bsr	_cfgDec
;-- only what the Gayle interface offers. Anything else is a typo, and a typo
;   must not quietly pick a timing a drive may not survive.
	cmp.l	#100,d0
	beq.s	_osp_ok
	cmp.l	#150,d0
	beq.s	_osp_ok
	cmp.l	#250,d0
	beq.s	_osp_ok
	cmp.l	#720,d0
	bne.s	_osp_out
_osp_ok:
	move.w	d0,CFG_AtapiSpeed(a5)
_osp_out:
	rts
_opt_speedkey:
	dc.b	"ATAPI_SPEED",0
	even

; One byte of policy needs no snapshot: a byte write is indivisible, so the
; unit task can never read half of it. What it still needs is to know what it
; last acted on, or a setting that changed and changed back would tear down a
; mounted medium for nothing.
_OptApplyPrefs:
	movem.l	d0-d1/a1,-(sp)
;-- the timing is read at the next identify, so publishing it needs no event
	move.w	CFG_AtapiSpeed(a5),CFD_AtapiSpeed(a4)
	moveq.l	#0,d0
	tst.b	CFG_AtapiOn(a5)
	beq.s	_oap_store
	moveq.l	#1,d0
_oap_store:
	cmp.b	CFD_AtapiOn(a4),d0
	beq.s	_oap_out
	move.b	d0,CFD_AtapiOn(a4)
	bset	#3,CFU_EventFlags(a3)
	move.l	CFU_CardSig(a3),d0
	move.l	CFU_Process(a3),a1
	CALLEXEC Signal
_oap_out:
	movem.l	(sp)+,d0-d1/a1
	rts

; Unit task only. d0 = 1 when the setting differs from the one this unit last
; acted on, and the unit is brought up to date either way.
_OptTakePending:
	move.b	CFD_AtapiOn(a4),d0
	cmp.b	CFU_OptOnSeen(a3),d0
	beq.s	_otp_same
	move.b	d0,CFU_OptOnSeen(a3)
	moveq.l	#1,d0
	rts
_otp_same:
	moveq.l	#0,d0
	rts


_OptReprobe:
	bsr	_OptTakePending
	tst.l	d0
	beq.w	_t_check		;the event was cancelled: touch nothing,
					;least of all a mounted optical medium
	tst.b	CFU_Optical(a3)
	bne.s	_orp_card		;a live optical unit: cycle it
	tst.b	CFU_OptRefused(a3)
	bne.s	_orp_card		;a drive we turned away is still in there:
					;take it back, since its CIS cannot be
					;read again until the card is owned
	tst.l	CFU_DriveSize(a3)
	beq.w	_t_check		;nothing here and nothing turned away, so
					;nothing to do. Cycling the handle on an
					;empty slot would cost the insertion the
					;next attach depends on.
	bsr	_OptMatchCIS		;an identified card is working: only an
	tst.l	d0			;optical one may be cycled under it
	beq.w	_t_check
_orp_card:
	clr.b	CFU_OptRefused(a3)
	clr.b	CFU_Optical(a3)
	clr.b	CFU_OptChanged(a3)
	clr.w	CFU_PLength(a3)
	clr.l	CFU_DriveSize(a3)
	clr.l	CFU_IDEAddr(a3)
	bsr	NotifyClients
	bsr	_MountAgentSignal
	bsr	_OptTimerStop
	moveq.l	#CARDF_REMOVEHANDLE,d0
	lea	CFU_CardHandle(a3),a1
	CALLCARD ReleaseCard
;-- the flags may only be touched while the handle is deregistered. Asking
;   without DELAYOWNERSHIP is what makes the answer mean something: with it,
;   OwnCard always says -1 and tells us nothing about whether we hold the card.
	clr.b	CFU_CardHandle+CAH_CardFlags(a3)
	lea	CFU_CardHandle(a3),a1
	CALLCARD OwnCard
	tst.l	d0
	bne.w	_t_check		;not ours yet: the grant arrives as an
					;insertion, and touching the card before
					;that is what failed at BeginCardAccess
	bra.w	_t_identify

; d0 = taskfile register 0..7, d1.b = value for writes. Scratch a0.
_OptRegAddress:
	tst.l	CFU_OptWiring(a3)
	beq.s	_ora_missing
	tst.l	CFU_IDEAddr(a3)
	beq.s	_ora_missing
	move.l	CFU_IDEAddr(a3),a0
	btst	#0,d0
	beq.s	_ora_even
	tst.b	CFU_OptOddLane(a3)
	beq.s	_ora_even		;the card speaks 8 bits: address it directly
	and.w	#$fffe,d0		;else reach it by the even offset below,
	add.l	#$10000,a0		;through the window
_ora_even:
	add.w	d0,a0
	rts
_ora_missing:
	sub.l	a0,a0
	rts
_OptWriteReg:
	bsr.s	_OptRegAddress
	move.l	a0,d0
	beq.s	_owr_out
	move.b	d1,(a0)
_owr_out:
	rts
_OptReadReg:
	bsr.s	_OptRegAddress
	move.l	a0,d0
	beq.s	_orr_missing
	moveq.l	#0,d0
	move.b	(a0),d0
	rts
_orr_missing:
	moveq	#-1,d0
	rts

_OptTimerStop:
	lea	CFU_TimeReq(a3),a1
	CALLEXEC _AbortIO
	lea	CFU_TimeReq(a3),a1
	CALLEXEC WaitIO
	move.b	#IOF_QUICK,CFU_TimeReq+IO_Flags(a3)
	rts
; A drive powered a moment ago is still spinning up; ATA/ATAPI allows it this
; long to report ready, and card removal still aborts the wait early.
_OptIdentDeadline:
	bsr	_OptTimerStop
	moveq.l	#31,d0
	bra.s	_OptTimer
_OptDeadline:
	bsr	_OptTimerStop
	moveq.l	#5,d0			;one deadline for the entire command
	bra.s	_OptTimer
_OptPollTimer:
	moveq.l	#1,d0
_OptTimer:
	lea	CFU_TimeReq(a3),a1
	move.w	#TR_ADDREQUEST,IO_Command(a1)
	move.l	d0,TR_Seconds(a1)
	clr.l	TR_Micros(a1)
	CALLEXEC SendIO
	rts

; d0 = nonbusy status, -1 = deadline/removal. Timer stays live across phases.
_OptWait:
	btst.b	#GAYLE_CCDET,GAYLE_STATUS
	beq.s	_ow_fail
	btst	#0,CFU_EventFlags(a3)
	bne.s	_ow_fail
	lea	CFU_TimeReq(a3),a1
	CALLEXEC CheckIO
	tst.l	d0
	bne.s	_ow_fail
	moveq.l	#7,d0
	bsr	_OptReadReg
	move.b	d0,CFU_IDEStatus(a3)
	btst	#7,d0
	bne.s	_OptWait
	rts
_ow_fail:
	moveq.l	#-1,d0
	rts

; Exact CIS already checked. Out: d0 = identified CD/DVD (media optional).
_OptIdentify:
	movem.l	d2-d7/a2/a5-a6,-(sp)
	move.b	#1,CFU_OptStage(a3)
	bsr	_OptTimerStop
	move.l	CFU_OptWiring(a3),a5
	lea	CFU_CardHandle(a3),a1
	CALLCARD BeginCardAccess	;the writes below configure the card, so
	tst.l	d0			;verify ownership before the first one
	beq.w	_oi_fail
	move.l	CFU_AttrPtr(a3),a0
	add.w	CFU_OptCfgBase(a3),a0	;TPCC_RADR, the mapped attribute offset
	move.l	a0,CFU_ConfigAddr(a3)
	move.b	#0,6(a0)		;socket/copy
	nop
	move.b	#$0f,4(a0)		;status acknowledge
	nop
	move.b	#0,2(a0)		;16-bit mode
	nop
	move.b	CFU_OptCfgIndex(a3),d0	;the entry the card offered us, with the
	or.b	#$40,d0			;level-mode bit the COR wants
	move.b	d0,(a0)
	bsr	Wait40
	move.l	CFU_IOPtr(a3),a0
	add.w	CFU_OptIoBase(a3),a0
	move.l	a0,CFU_IDEAddr(a3)
	move.l	CFU_IOPtr(a3),a0
	add.w	CFU_OptCtlBase(a3),a0
	move.l	a0,CFU_OptControl(a3)
	lea	CFU_CardHandle(a3),a2
	moveq.l	#0,d0
	move.w	CFD_AtapiSpeed(a4),d0	;ATAPI_SPEED when prefs named one, else
	bne.s	_oi_speed		;the slowest the interface offers, which
	move.w	OW_Timing(a5),d0	;is what the drive we have was tested at
_oi_speed:
	move.l	a2,a1
	CALLCARD CardAccessSpeed
	bsr	ConfigureHBA
	move.l	CFU_OptControl(a3),a0
	move.b	#2,(a0)			;nIEN: poll instead of acknowledging IRQs
	move.b	#1,CFU_Optical(a3)
	clr.b	CFU_ReceiveMode(a3)
	clr.b	CFU_OptChanged(a3)
	bsr	_OptReportProbe
	ifd	ATAPI_TRACE
	bsr	_OptDumpRegs
	endc
	bsr	_OptIdentDeadline
	move.b	#2,CFU_OptStage(a3)
	moveq.l	#6,d0
	move.l	#$a0,d1
	bsr	_OptWriteReg
	bsr	_OptWait
	tst.l	d0
	bmi.w	_oi_stopfail
	move.b	#3,CFU_OptStage(a3)
	moveq.l	#7,d0
	move.l	#$a1,d1
	bsr	_OptWriteReg
_oi_drq:
	bsr	_OptWait
	tst.l	d0
	bmi.w	_oi_stopfail
	btst	#0,d0
	bne.w	_oi_stopfail
	btst	#3,d0
	beq.s	_oi_drq
	move.l	CFU_IDEAddr(a3),a0
	lea	CFU_ConfigBlock(a3),a1
	move.w	#255,d2
_oi_words:
	move.w	(a0),d0
	rol.w	#8,d0			;IDENTIFY words are little-endian
	move.w	d0,(a1)+
	dbf	d2,_oi_words
	move.b	#4,CFU_OptStage(a3)
	bsr	_OptWait
	tst.l	d0
	bmi.w	_oi_stopfail
	and.b	#$29,d0
	bne.w	_oi_stopfail
	move.w	CFU_ConfigBlock(a3),d0
	move.w	d0,d1
	and.w	#$df00,d1
	cmp.w	#$8500,d1		;packet device, peripheral type 5
	bne.s	_oi_stopfail
	and.w	#3,d0
	cmp.w	#1,d0
	bhi.s	_oi_stopfail
	lsl.w	#2,d0
	add.w	#12,d0
	move.w	d0,CFU_PLength(a3)
	bsr	_OptTimerStop
	lea	CFU_CardHandle(a3),a1
	CALLCARD EndCardAccess
	move.b	#5,CFU_OptStage(a3)
	moveq.l	#$12,d0
	moveq.l	#36,d1
	bsr	_OptInternal
	tst.l	d0
	bne.s	_oi_fail
	cmp.l	#36,CFU_OptReq+SCSI_Actual(a3)
	bne.s	_oi_fail
	cmp.b	#5,CFU_OptData(a3)
	bne.s	_oi_fail
	btst	#7,CFU_OptData+1(a3)
	beq.s	_oi_fail
	move.l	#2048,CFU_BlockSize(a3)
	move.w	#11,CFU_BlockShift(a3)
	clr.l	CFU_DriveSize(a3)
	bsr	_OptRefresh
	move.l	d0,CFU_DriveSize(a3)
	bsr	_OptPollTimer
	bsr	_OptReportReady
	moveq.l	#1,d0
	bra.s	_oi_out
_oi_stopfail:
	bsr	_OptTimerStop
	lea	CFU_CardHandle(a3),a1
	CALLCARD EndCardAccess
_oi_fail:
	bsr	_OptReportFailure
	clr.b	CFU_Optical(a3)
	clr.w	CFU_PLength(a3)
	clr.l	CFU_DriveSize(a3)
	clr.l	CFU_IDEAddr(a3)
	moveq.l	#0,d0
_oi_out:
	movem.l	(sp)+,d2-d7/a2/a5-a6
	rts

; Public SCSICmd: validate, execute, autosense without replacing caller status.
_OptPacket:
	movem.l	d2-d7/a2/a5-a6,-(sp)
	clr.b	CFU_IDESense(a3)	;what the last command said is not evidence
	clr.b	CFU_IDEAsc(a3)		;about this one
	move.l	a0,a5
	clr.l	SCSI_Actual(a5)
	clr.w	SCSI_CmdActual(a5)
	clr.w	SCSI_SenseActual(a5)
	clr.b	SCSI_Status(a5)
	moveq.l	#IOERR_BADLENGTH,d0
	move.w	SCSI_CmdLength(a5),d1
	cmp.w	#6,d1
	blo.w	_op_out
	cmp.w	CFU_PLength(a3),d1
	bhi.w	_op_out
	move.l	SCSI_Command(a5),d2
	beq.w	_op_out
	move.l	SCSI_Length(a5),d1
	bmi.w	_op_out
	beq.s	_op_valid
	move.l	SCSI_Data(a5),d2
	beq.w	_op_out
	add.l	d1,d2
	bcs.w	_op_out
_op_valid:
	moveq.l	#0,d6
	move.b	CFU_OptChanged(a3),d6
	move.l	d6,-(sp)		;_OptRaw uses d6 for remaining bytes
	bsr	_OptRaw
	move.l	(sp)+,d6		;change latched before this command
	move.l	d0,d7
	cmp.b	#2,SCSI_Status(a5)
	bne.w	_op_result
	move.l	SCSI_Command(a5),a0
	cmp.b	#3,(a0)			;do not recurse on REQUEST SENSE
	beq.w	_op_result
	btst	#1,SCSI_Flags(a5)
	beq.w	_op_result		;manual sense must remain available
	move.l	a5,-(sp)
	moveq.l	#3,d0
	moveq.l	#18,d1
	bsr	_OptInternal
	move.l	(sp)+,a5
	tst.l	d0
	bne.w	_op_result
	cmp.l	#14,CFU_OptReq+SCSI_Actual(a3)
	blo.s	_op_sensecopy		;short replies still belong to the caller
;-- Only current fixed-format sense authorizes a retry. Preserve other
;   response formats for the caller without decoding them as fixed format.
	move.b	CFU_OptData(a3),d0
	and.b	#$7f,d0
	cmp.b	#$70,d0
	bne.s	_op_sensecopy
	cmp.b	#6,CFU_OptData+7(a3)
	blo.s	_op_sensecopy		;ASC/ASCQ not declared in this response
	move.b	CFU_OptData+2(a3),d0
	and.b	#15,d0
	move.b	d0,CFU_IDESense(a3)
	move.b	CFU_OptData+12(a3),CFU_IDEAsc(a3)
;-- _OptRaw conservatively latches any unit attention. A confirmed reset
;   restores the earlier latch; it must not erase a pending media change.
	cmp.b	#6,d0
	bne.s	_op_sensecopy
	cmp.b	#$28,CFU_IDEAsc(a3)
	beq.s	_op_senseatt
	cmp.b	#$29,CFU_IDEAsc(a3)
	bne.s	_op_sensecopy
	move.b	d6,CFU_OptChanged(a3)
	bra.s	_op_sensecopy
_op_senseatt:
	move.b	#1,CFU_OptChanged(a3)
_op_sensecopy:
	btst	#1,SCSI_Flags(a5)
	beq.s	_op_result
	move.l	SCSI_SenseData(a5),d0
	beq.s	_op_result
	move.l	d0,a1
	move.l	CFU_OptReq+SCSI_Actual(a3),d1
	cmp.w	SCSI_SenseLength(a5),d1
	bls.s	_op_senselen
	move.w	SCSI_SenseLength(a5),d1
_op_senselen:
	add.l	d1,d0
	bcs.s	_op_result
	move.w	d1,SCSI_SenseActual(a5)
	lea	CFU_OptData(a3),a0
	bra.s	_op_sensetest
_op_sensebyte:
	move.b	(a0)+,(a1)+
_op_sensetest:
	dbf	d1,_op_sensebyte
_op_result:
	move.l	d7,d0
_op_out:
	movem.l	(sp)+,d2-d7/a2/a5-a6
	rts

; a5 = validated SCSICmd. Polling PIO, one five-second deadline.
_OptRaw:
	move.l	SCSI_Data(a5),a2
	move.l	SCSI_Length(a5),d6
	move.b	#OPT_LOOKS,CFU_OptLooks(a3)
	bsr	_OptDeadline
	lea	CFU_CardHandle(a3),a1
	CALLCARD BeginCardAccess
	tst.l	d0
	beq.w	_or_noaccess
	bsr	_OptWait
	tst.l	d0
	bmi.w	_or_timeout
	btst	#3,d0
	bne.w	_or_error
	moveq.l	#1,d0
	moveq.l	#0,d1
	bsr	_OptWriteReg		;features: PIO
	moveq.l	#4,d0
	moveq.l	#0,d1
	bsr	_OptWriteReg
	moveq.l	#5,d0
	moveq.l	#$80,d1		;32768-byte phase limit
	bsr	_OptWriteReg
	moveq.l	#7,d0
	move.l	#$a0,d1
	bsr	_OptWriteReg
_or_cdbwait:
	bsr	_OptWait
	tst.l	d0
	bmi.w	_or_timeout
	btst	#0,d0
	bne.w	_or_error
	btst	#3,d0
	beq.s	_or_cdbwait
	moveq.l	#2,d0
	bsr	_OptReadReg
	and.b	#3,d0
	cmp.b	#1,d0
	bne.w	_or_error
	move.l	SCSI_Command(a5),a1
	move.w	SCSI_CmdLength(a5),d2
	move.w	d2,SCSI_CmdActual(a5)
	move.w	CFU_PLength(a3),d3
	move.l	CFU_IDEAddr(a3),a0
_or_cdb:
	moveq.l	#0,d0
	tst.w	d2
	beq.s	_or_cdbpad
	move.b	(a1)+,d0
	subq.w	#1,d2
_or_cdbpad:
	lsl.w	#8,d0
	tst.w	d2
	beq.s	_or_cdbword
	move.b	(a1)+,d0
	subq.w	#1,d2
_or_cdbword:
	move.w	d0,(a0)
	subq.w	#2,d3
	bne.s	_or_cdb
_or_phase:
	bsr	_OptWait
	tst.l	d0
	bmi.w	_or_timeout
	btst	#0,d0
	bne.w	_or_error
	btst	#3,d0
	beq.w	_or_complete
	moveq.l	#2,d0
	bsr	_OptReadReg
	and.b	#3,d0
	moveq.l	#0,d1
	btst	#0,SCSI_Flags(a5)
	beq.s	_or_direction
	moveq.l	#2,d1
_or_direction:
	cmp.b	d1,d0
	bne.w	_or_error
	moveq.l	#5,d0
	bsr	_OptReadReg
	move.w	d0,d2
	lsl.w	#8,d2
	moveq.l	#4,d0
	bsr	_OptReadReg
	move.b	d0,d2
	and.l	#$ffff,d2
	beq.w	_or_error
	cmp.l	d6,d2
	bhi.w	_or_error		;never overrun the caller buffer
	sub.l	d2,d6
	move.l	d2,d3
	move.l	CFU_IDEAddr(a3),a0
	move.l	a2,d0
	btst	#0,d0
	bne.s	_or_unaligned
	btst	#0,SCSI_Flags(a5)
	beq.s	_or_writealigned
_or_readaligned:
	cmp.l	#2,d2
	blo.s	_or_readtail
	move.w	(a0),(a2)+
	subq.l	#2,d2
	bra.s	_or_readaligned
_or_readtail:
	tst.l	d2
	beq.s	_or_moved
	bra.s	_or_read
_or_writealigned:
	cmp.l	#2,d2
	blo.s	_or_writetail
	move.w	(a2)+,(a0)
	subq.l	#2,d2
	bra.s	_or_writealigned
_or_writetail:
	tst.l	d2
	beq.s	_or_moved
	bra.s	_or_write
_or_unaligned:
	btst	#0,SCSI_Flags(a5)
	beq.s	_or_write
_or_read:
	move.w	(a0),d0
	move.w	d0,d1
	lsr.w	#8,d0
	move.b	d0,(a2)+
	subq.l	#1,d2
	beq.s	_or_moved
	move.b	d1,(a2)+
	subq.l	#1,d2
	bne.s	_or_read
	bra.s	_or_moved
_or_write:
	moveq.l	#0,d0
	move.b	(a2)+,d0
	lsl.w	#8,d0
	subq.l	#1,d2
	beq.s	_or_writeword
	move.b	(a2)+,d0
	subq.l	#1,d2
_or_writeword:
	move.w	d0,(a0)
	tst.l	d2
	bne.s	_or_write
_or_moved:
	add.l	d3,SCSI_Actual(a5)
	move.b	#OPT_LOOKS,CFU_OptLooks(a3)	;data moved: the drive is alive
	bra.w	_or_phase
_or_complete:
;-- Measured drives can lag before or between bursts. Recheck briefly,
;   bounded by the command deadline; legitimate short replies still complete.
	move.l	SCSI_Actual(a5),d0
	cmp.l	SCSI_Length(a5),d0
	bhs.s	_or_cstatus
	tst.b	CFU_OptLooks(a3)
	beq.s	_or_cstatus
	subq.b	#1,CFU_OptLooks(a3)
	bra.w	_or_phase
_or_cstatus:
	moveq.l	#2,d0
	bsr	_OptReadReg
	and.b	#3,d0
	cmp.b	#3,d0
	bne.s	_or_error
	moveq.l	#0,d4
	bra.s	_or_stop
_or_timeout:
	moveq.l	#TDERR_NOTSPECIFIED,d4
	btst.b	#GAYLE_CCDET,GAYLE_STATUS
	bne.s	_or_stop
	moveq.l	#TDERR_DISKCHANGED,d4
	bra.s	_or_stop
_or_error:
	moveq.l	#TDERR_NOTSPECIFIED,d4
	btst	#0,CFU_IDEStatus(a3)
	beq.s	_or_stop
	moveq.l	#1,d0
	bsr	_OptReadReg
	lsr.b	#4,d0
	move.b	d0,CFU_IDESense(a3)
	cmp.b	#6,d0
	bne.s	_or_sensekey
	move.b	#1,CFU_OptChanged(a3)
_or_sensekey:
	move.b	#2,SCSI_Status(a5)
	moveq.l	#45,d4
_or_stop:
	tst.l	d4
	beq.s	_or_endaccess
	cmp.l	#45,d4
	beq.s	_or_endaccess
	bsr	_OptRecover
_or_endaccess:
	lea	CFU_CardHandle(a3),a1
	CALLCARD EndCardAccess
	bra.s	_or_timerstop
_or_noaccess:
	moveq.l	#TDERR_DISKCHANGED,d4
_or_timerstop:
	bsr	_OptTimerStop
	move.l	d4,d0
	rts

; Abort an incomplete phase without touching a removed card.
_OptRecover:
	btst.b	#GAYLE_CCDET,GAYLE_STATUS
	beq.s	_ore_out
	btst	#0,CFU_EventFlags(a3)
	bne.s	_ore_out
	move.l	CFU_OptControl(a3),a0
	move.b	#6,(a0)		;SRST + nIEN
	moveq.l	#9,d0
_ore_delay:
	tst.b	A_Pb
	dbf	d0,_ore_delay
	move.b	#2,(a0)
	move.b	#1,CFU_OptChanged(a3)
_ore_out:
	rts

; d0 = opcode, d1 = allocation length (0/8/18/36). Does not autosense.
_OptInternal:
	movem.l	d2-d7/a2/a5-a6,-(sp)
	move.l	d0,d2
	move.l	d1,d3
	lea	CFU_OptCmd(a3),a0
	moveq.l	#0,d0
	move.l	d0,(a0)+
	move.l	d0,(a0)+
	move.l	d0,(a0)+
	move.l	d0,(a0)
	lea	CFU_OptReq(a3),a5
	lea	CFU_OptData(a3),a0
	move.l	a0,SCSI_Data(a5)
	move.l	d3,SCSI_Length(a5)
	clr.l	SCSI_Actual(a5)
	lea	CFU_OptCmd(a3),a0
	move.l	a0,SCSI_Command(a5)
	move.b	d2,(a0)
	move.b	d3,4(a0)
	move.w	#6,SCSI_CmdLength(a5)
	cmp.b	#$25,d2
	bne.s	_oin_ready
	clr.b	4(a0)
	move.w	#10,SCSI_CmdLength(a5)
_oin_ready:
	clr.w	SCSI_CmdActual(a5)
	move.w	#SCSIF_READ<<8,SCSI_Flags(a5)
	bsr	_OptRaw
	movem.l	(sp)+,d2-d7/a2/a5-a6
	rts

; Refresh capacity; UA is latched independently of capacity equality.
_OptRefresh:
	movem.l	d2-d7/a2/a5-a6,-(sp)
	moveq.l	#0,d0			;TEST UNIT READY
	moveq.l	#0,d1
	bsr	_OptInternal
	tst.l	d0
	beq.s	_orf_capacity
	moveq.l	#3,d0
	moveq.l	#18,d1
	bsr	_OptInternal
	tst.l	d0
	bne.s	_orf_absent
	cmp.l	#14,CFU_OptReq+SCSI_Actual(a3)
	blo.s	_orf_absent
	move.b	CFU_OptData(a3),d0
	and.b	#$7f,d0
	cmp.b	#$70,d0		;only current fixed sense carries this key
	bne.s	_orf_absent
	move.b	CFU_OptData+2(a3),d0
	and.b	#15,d0
	cmp.b	#6,d0
	bne.s	_orf_absent
	move.b	#1,CFU_OptChanged(a3)
_orf_capacity:
	tst.b	CFU_OptChanged(a3)
	bne.s	_orf_readcap
	move.l	CFU_DriveSize(a3),d0
	bne.s	_orf_out			;idle poll needs only TEST UNIT READY
_orf_readcap:
	moveq.l	#$25,d0
	moveq.l	#8,d1
	bsr	_OptInternal
	tst.l	d0
	bne.s	_orf_absent
	cmp.l	#8,CFU_OptReq+SCSI_Actual(a3)
	bne.s	_orf_absent
	cmp.l	#2048,CFU_OptData+4(a3)
	bne.s	_orf_absent
	move.l	CFU_OptData(a3),d0
	addq.l	#1,d0
	beq.s	_orf_absent
	bra.s	_orf_out
_orf_absent:
	moveq.l	#0,d0
_orf_out:
	movem.l	(sp)+,d2-d7/a2/a5-a6
	rts

_OptPoll:
	lea	CFU_TimeReq(a3),a1
	CALLEXEC CheckIO
	tst.l	d0
	beq.s	_opl_out
	bsr	_OptTimerStop
	bsr	_OptRefresh
	move.l	CFU_DriveSize(a3),d1
	move.l	d0,CFU_DriveSize(a3)
	cmp.l	d0,d1
	bne.s	_opl_changed
	tst.b	CFU_OptChanged(a3)
	beq.s	_opl_timer
_opl_changed:
	clr.b	CFU_OptChanged(a3)
	bsr	NotifyClients
	bsr	_MountAgentSignal
_opl_timer:
	bsr	_OptPollTimer
_opl_out:
	rts

	include	"cfd_atapi_debug.i"
	include	"cfd_atapi_wiring.i"

; Append the four ATAPI bytes: bound unit, optical unit identified, setting,
; and what the wiring in the slot is.
_OptConfig:
	move.l	d0,-(sp)
	moveq.l	#0,d0
	tst.l	CFU_OptWiring(a3)
	beq.s	_ocf_bound
	moveq.l	#1,d0
_ocf_bound:
	move.b	d0,(a0)+		;12: this unit is bound to the wiring
	move.b	CFU_Optical(a3),(a0)+	;13: an optical unit was identified on
					;    it, which says nothing about media
	moveq.l	#0,d0
	tst.b	CFD_AtapiOn(a4)
	beq.s	_ocf_set
	moveq.l	#1,d0
_ocf_set:
	move.b	d0,(a0)+		;14: the setting
	moveq.l	#1,d0
	tst.w	CFU_OptCfgBase(a3)
	beq.s	_ocf_notours
	tst.w	CFU_OptIoBase(a3)
	beq.s	_ocf_notours
	tst.w	CFU_OptCtlBase(a3)
	bne.s	_ocf_wire
_ocf_notours:
	moveq.l	#2,d0			;an entry we cannot drive, whatever it is
	tst.b	CFU_OptAtaDisk(a3)
	beq.s	_ocf_wire		;either tuple announcing a disk is enough:
	moveq.l	#0,d0			;a card may carry FUNCE without FUNCID
_ocf_wire:
	move.b	d0,(a0)+		;15: 0 none, 1 supported, 2 unsupported
	move.l	(sp)+,d0
	rts

; Trackdisk byte addressing must not truncate offsets or wrap READ(10) LBAs.
_OptRead64:
	movem.l	d2-d3,-(sp)
	move.l	IO_Actual(a2),d2
	clr.l	IO_Actual(a2)
	moveq	#0,d0
	move.l	IO_Length(a2),d1
	beq.s	_ord_out
	moveq	#IOERR_BADLENGTH,d0
	move.l	IO_Offset(a2),d3
	or.l	d1,d3
	and.l	#2047,d3
	bne.s	_ord_out
	cmp.l	#2048,d2
	bhs.s	_ord_out
	move.l	IO_Data(a2),d3
	beq.s	_ord_out
	move.l	d3,a1
	add.l	d1,d3
	bcs.s	_ord_out
	moveq	#11,d3
	lsr.l	d3,d1
	ror.l	d3,d2
	move.l	IO_Offset(a2),d0
	lsr.l	d3,d0
	or.l	d2,d0
	move.l	d0,d2
	add.l	d1,d2
	bcs.s	_ord_range
	cmp.l	CFU_DriveSize(a3),d2
	bhi.s	_ord_range
	bsr	_ReadBlocks
	moveq	#11,d3
	lsl.l	d3,d0
	move.l	d0,IO_Actual(a2)
	moveq	#0,d0
	move.b	CFU_IOErr(a3),d0
	bra.s	_ord_out
_ord_range:
	moveq	#TDERR_DISKCHANGED,d0
	tst.l	CFU_DriveSize(a3)
	beq.s	_ord_out
	moveq	#IOERR_BADLENGTH,d0
_ord_out:
	movem.l	(sp)+,d2-d3
	rts
