; The card declares 16-bit I/O without 8-bit support: even registers answer at
; their own offset, odd ones through the +$10000 window addressed by the EVEN
; offset below them. Measured on the drive: byte 0x174 reads 0x14 and the lane
; at 0x174 reads 0x175 = 0xEB, the ATAPI signature.

ATAPI_TIMING	= 720			;ns, the slowest Gayle timing, tested on the I2

ATAPI_CISMAX	= 512			;tuples are not chased past this byte
ATAPI_LOOKS	= 64			;looks at a phase that says it is done
					;before the data is in, reset by progress

; d1 = CIS byte offset; d0 = the byte. Attribute memory answers every other
; host byte, so a logical offset doubles.
_AtapiCisByte:
	move.l	a0,-(sp)
	move.l	CFU_AttrPtr(a3),a0
	add.l	d1,a0
	add.l	d1,a0
	moveq.l	#0,d0
	move.b	(a0),d0
	move.l	(sp)+,a0
	rts

; d4 = offset; d0 = the byte there. d1 is left alone for the tuple walk.
_AtapiCisByteAt:
	move.l	d1,-(sp)
	move.l	d4,d1
	bsr	_AtapiCisByte
	move.l	(sp)+,d1
	rts

; d4 = cursor, d5 = limit; d0 = the byte with d4 advanced, or -1 past the end.
_AtapiCisTake:
	cmp.l	d5,d4
	bhs.s	_oct_end
	move.l	d1,-(sp)
	move.l	d4,d1
	bsr	_AtapiCisByte
	move.l	(sp)+,d1
	addq.l	#1,d4
	rts
_oct_end:
	moveq.l	#-1,d0
	rts

; d0 = a two-bit size code; d0 = how many bytes it stands for.
_AtapiCisSize:
	cmp.l	#3,d0
	bne.s	_ocz_out
	moveq.l	#4,d0			;the codes are 0, 1, 2 and 4 bytes
_ocz_out:
	rts

; d0 = byte count (0..4); d0 = the little-endian value, or -1 past the end.
_AtapiCisValue:
	movem.l	d1-d3,-(sp)
	move.l	d0,d2			;bytes still to read
	moveq.l	#0,d3			;assembled value
	moveq.l	#0,d1			;shift for the next byte
	tst.l	d2
	beq.s	_ocv_done		;a zero-byte field is simply absent
_ocv_byte:
	bsr	_AtapiCisTake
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
_AtapiCisSkipPow:
	movem.l	d2-d3,-(sp)
	bsr	_AtapiCisTake
	tst.l	d0
	bmi.s	_ocp_out
	move.l	d0,d3			;parameter selection
	moveq.l	#7,d2
_ocp_bit:
	btst	d2,d3
	beq.s	_ocp_next
_ocp_ext:
	bsr	_AtapiCisTake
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
_AtapiCisSkipTime:
	movem.l	d2-d3,-(sp)
	bsr	_AtapiCisTake
	tst.l	d0
	bmi.s	_ocs_out
	move.l	d0,d3
	move.l	d3,d2
	and.l	#3,d2
	cmp.l	#3,d2
	beq.s	_ocs_ready
	bsr	_AtapiCisSkipVal
	tst.l	d0
	bmi.s	_ocs_out
_ocs_ready:
	move.l	d3,d2
	lsr.l	#2,d2
	and.l	#7,d2
	cmp.l	#7,d2
	beq.s	_ocs_resv
	bsr	_AtapiCisSkipVal
	tst.l	d0
	bmi.s	_ocs_out
_ocs_resv:
	move.l	d3,d2
	lsr.l	#5,d2
	and.l	#7,d2
	cmp.l	#7,d2
	beq.s	_ocs_ok
	bsr	_AtapiCisSkipVal
	tst.l	d0
	bmi.s	_ocs_out
_ocs_ok:
	moveq.l	#0,d0
_ocs_out:
	movem.l	(sp)+,d2-d3
	rts

_AtapiCisSkipVal:
	bsr	_AtapiCisTake
	tst.l	d0
	bmi.s	_ocw_out
	btst	#7,d0
	bne.s	_AtapiCisSkipVal
	moveq.l	#0,d0
_ocw_out:
	rts

; Walk the CIS to its END tuple, keeping the configuration register base and
; the addresses of the first entry we can drive. Tuples may sit anywhere in the chain; only
; the length bytes are trusted, and only as far as ATAPI_CISMAX.
; Out: d0 = 1 when the chain ended properly, 0 when it is malformed.
_AtapiWalkCIS:
	movem.l	d1-d7/a0-a2,-(sp)
	clr.w	CFU_AtapiCfgBase(a3)
	clr.w	CFU_AtapiIoBase(a3)
	clr.w	CFU_AtapiCtlBase(a3)
	clr.b	CFU_AtapiCfgIndex(a3)	;nothing here may survive the last card
	clr.b	CFU_AtapiIface(a3)
	clr.b	CFU_AtapiOddLane(a3)
	clr.b	CFU_AtapiCfgLast(a3)
	moveq.l	#0,d1
_owc_tuple:
	cmp.l	#ATAPI_CISMAX,d1
	bhs.w	_owc_bad		;no END within reach
	bsr	_AtapiCisByte
	cmp.b	#$ff,d0
	beq.w	_owc_done
	tst.b	d0
	beq.w	_owc_bad		;attribute memory has not come up
	move.l	d0,d7			;d7 = tuple code
	addq.l	#1,d1
	cmp.l	#ATAPI_CISMAX,d1
	bhs.w	_owc_bad
	bsr	_AtapiCisByte
	cmp.b	#$ff,d0
	beq.w	_owc_bad		;a link byte of $ff is not a length
	move.l	d0,d6			;d6 = data length
	addq.l	#1,d1			;d1 = first data byte
	move.l	d1,d5
	add.l	d6,d5			;d5 = next tuple
	cmp.l	#ATAPI_CISMAX,d5
	bhi.w	_owc_bad
	cmp.w	#CISTPL_CONFIG,d7
	beq.w	_owc_config
	cmp.w	#CISTPL_CFTABLE,d7
	beq.w	_owc_cftable
_owc_next:
	move.l	d5,d1
	bra.w	_owc_tuple

;-- CONFIG: TPCC_SZ, TPCC_LAST, then the register base, little endian
_owc_config:
	tst.w	CFU_AtapiCfgBase(a3)
	bne.w	_owc_next
	cmp.w	#4,d6
	blo.w	_owc_bad
	bsr	_AtapiCisByte		;d1 still addresses TPCC_SZ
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
	bsr	_AtapiCisByteAt		;TPCC_LAST
	move.b	d0,CFU_AtapiCfgLast(a3)
	addq.l	#1,d4			;past TPCC_SZ and TPCC_LAST
	moveq.l	#0,d2			;assembled base
	moveq.l	#0,d0			;shift
_owc_radr:
	move.l	d4,d1
	movem.l	d0/d2-d3,-(sp)
	bsr	_AtapiCisByte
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
	bsr	_AtapiCisByte
	btst	#0,d0
	beq.w	_owc_bad		;no configuration option register to write
	move.w	d2,CFU_AtapiCfgBase(a3)
	bra.w	_owc_next
;-- CFTABLE_ENTRY: the fields before the I/O descriptor are variable length,
;   so they have to be decoded rather than counted. An entry we cannot drive
;   is skipped, not fatal: other entries describe wiring meant for other hosts.
_owc_cftable:
	tst.w	CFU_AtapiIoBase(a3)
	beq.s	_owc_cfparse
	tst.w	CFU_AtapiCtlBase(a3)
	bne.w	_owc_next		;the first entry we can drive wins, and it
_owc_cfparse:				;has to have given us both halves
	clr.w	CFU_AtapiIoBase(a3)	;half an entry is worth nothing, and the
	clr.w	CFU_AtapiCtlBase(a3)	;next one must not inherit it
	tst.w	CFU_AtapiCfgBase(a3)
	beq.w	_owc_skip		;no CONFIG yet: nothing bounds the index,
					;and entries may precede it in the chain
	move.l	d1,d4			;d4 = cursor inside the tuple
	bsr	_AtapiCisTake
	tst.l	d0
	bmi.w	_owc_bad
	move.l	d0,d3
	and.l	#$3f,d3
	cmp.b	CFU_AtapiCfgLast(a3),d3
	bhi.w	_owc_skip		;an index the card says it does not have
	move.b	d3,CFU_AtapiCfgIndex(a3)	;configuration index, for the COR write
	move.l	d0,d2			;keep DEFAULT while reading the interface
	btst	#7,d0
	beq.s	_owc_ifdefault
	bsr	_AtapiCisTake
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
	move.b	CFU_AtapiIface(a3),d0
_owc_ifsave:
	btst	#6,d2			;only DEFAULT entries change inheritance
	beq.s	_owc_iface
	move.b	d0,CFU_AtapiIface(a3)
_owc_iface:
	tst.b	d0
	beq.w	_owc_skip		;not the I/O interface we drive
_owc_fs:
	bsr	_AtapiCisTake
	tst.l	d0
	bmi.w	_owc_bad
	move.l	d0,d3			;d3 = feature selection
	move.l	d3,d2
	and.l	#3,d2			;power description structures
	beq.s	_owc_timing
_owc_pow:
	bsr	_AtapiCisSkipPow
	tst.l	d0
	bmi.w	_owc_bad
	subq.l	#1,d2
	bne.s	_owc_pow
_owc_timing:
	btst	#2,d3
	beq.s	_owc_io
	bsr	_AtapiCisSkipTime
	tst.l	d0
	bmi.w	_owc_bad
_owc_io:
	btst	#3,d3
	beq.w	_owc_skip		;no I/O space: not a taskfile entry
	bsr	_AtapiCisTake
	tst.l	d0
	bmi.w	_owc_bad
	move.l	d0,d2			;d2 = TPCE_IO
	btst	#6,d2
	beq.w	_owc_skip		;the data port is read as words, so 16 bits
					;are what the transport needs
	st	CFU_AtapiOddLane(a3)	;without 8-bit support an odd register only
	btst	#5,d2			;answers through the window; a card that has
	beq.s	_owc_lane		;it lets us address the register itself
	clr.b	CFU_AtapiOddLane(a3)
_owc_lane:
	btst	#7,d2
	beq.w	_owc_skip		;without ranges there is nothing to bind
	bsr	_AtapiCisTake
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
	bsr	_AtapiCisSize
	bsr	_AtapiCisValue		;range address
	tst.l	d0
	bmi.s	_owc_rbad
	move.l	d0,-(sp)
	move.l	d2,d0
	lsr.l	#6,d0
	and.l	#3,d0
	bsr	_AtapiCisSize
	bsr	_AtapiCisValue		;range length, one less than the count
	move.l	(sp)+,d1
	tst.l	d0
	bmi.s	_owc_rbad
	cmp.l	#7,d0
	blo.s	_owc_rctl		;shorter than a taskfile
	tst.w	CFU_AtapiIoBase(a3)
	bne.s	_owc_rnext		;the first wide range is the taskfile
	move.w	d1,CFU_AtapiIoBase(a3)
	bra.s	_owc_rnext
_owc_rctl:
	cmp.l	#1,d0
	bne.s	_owc_rnext		;device control is two registers, no more
	tst.w	CFU_AtapiCtlBase(a3)
	bne.s	_owc_rnext
	move.w	d1,CFU_AtapiCtlBase(a3)
_owc_rnext:
	move.l	(sp),d1
	subq.l	#1,d1
	move.l	d1,(sp)
	bne.s	_owc_range
	addq.l	#4,sp
	tst.w	CFU_AtapiIoBase(a3)
	beq.s	_owc_skip
	tst.w	CFU_AtapiCtlBase(a3)
	beq.s	_owc_skip
	bra.w	_owc_next		;bound: this entry describes our wiring
_owc_rbad:
	addq.l	#4,sp
	bra.w	_owc_bad
_owc_skip:
	clr.w	CFU_AtapiIoBase(a3)	;a partial match binds nothing
	clr.w	CFU_AtapiCtlBase(a3)
	bra.w	_owc_next

_owc_done:
	moveq.l	#1,d0
	bra.s	_owc_out
_owc_bad:
	clr.w	CFU_AtapiCfgBase(a3)	;nothing here can be trusted
	clr.w	CFU_AtapiIoBase(a3)
	clr.w	CFU_AtapiCtlBase(a3)
	moveq.l	#0,d0
_owc_out:
	movem.l	(sp)+,d1-d7/a0-a2
	rts

; Decide whether a card the ATA gate refused is a drive. No card register is
; written on this path.
; Out: d0 = 0 no wiring we drive, the card is released; 1 wiring we drive and
;      ATAPI is switched on; -1 wiring we drive but ATAPI is off, which releases
;      the card with no optical register written so another driver can own it.
_AtapiMatchCIS:
	movem.l	d1-d2/a0-a1,-(sp)
	bsr	_AtapiTakePending		;keep the unit's view of the setting current
	st	CFU_AtapiJudged(a3)
	clr.b	CFU_AtapiBound(a3)
	bsr	_AtapiWalkCIS
	tst.l	d0
	beq.s	_omc_none		;a chain we cannot parse is not a candidate
	tst.w	CFU_AtapiCfgBase(a3)
	beq.s	_omc_none
	tst.w	CFU_AtapiIoBase(a3)
	beq.s	_omc_none
	tst.w	CFU_AtapiCtlBase(a3)
	beq.s	_omc_none		;nothing to drive
	tst.b	CFD_AtapiOn(a4)
	beq.s	_omc_disabled
	move.b	#1,CFU_AtapiBound(a3)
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
_AtapiParsePrefs:
	movem.l	d2/a2,-(sp)
	clr.b	CFG_AtapiOn(a5)
	clr.b	CFG_AtapiLegacy(a5)
	clr.w	CFG_AtapiSpeed(a5)
	tst.b	CFG_Trunc(a5)
	bne.w	_opp_out
	lea	CFG_Buf(a5),a0
	moveq.l	#0,d2			;settings seen
_opp_line:
	bsr	_AtapiSkipSpace
	tst.b	(a0)
	beq.w	_opp_out
	move.l	a0,a2			;line start, for the skip path
	lea	_atapi_key(pc),a1
	bsr	_AtapiKeyMatch
	tst.l	d0
	bne.s	_opp_value
	move.l	a2,a0
	lea	_atapi_oldkey(pc),a1
	bsr	_AtapiKeyMatch
	tst.l	d0
	bne.s	_opp_legacy
	move.l	a2,a0
	lea	_atapi_oldlist(pc),a1
	bsr	_AtapiKeyMatch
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
	bsr	_AtapiSkipSpace
	cmp.b	#'=',(a0)
	bne.s	_opp_digit
	addq.l	#1,a0
	bsr	_AtapiSkipSpace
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
	bsr	_AtapiSkipSpace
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
_atapi_key:
	dc.b	"ATAPI",0
_atapi_oldkey:
	dc.b	"ATAPI_PROFILE",0
_atapi_oldlist:
	dc.b	"ATAPI_ALLOW",0
	even


; a0 = text, a1 = key; d0 = 1 and a0 past the key when it is followed by a
; separator or by the end of the line, else d0 = 0 and a0 unmoved. A bare key
; has to be recognised here so the parser can reject it as a missing value,
; rather than pass it off as somebody else's setting.
_AtapiKeyMatch:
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
_AtapiSkipSpace:
	move.b	(a0),d0
	cmp.b	#' ',d0
	beq.s	_oss_next
	cmp.b	#9,d0
	bne.s	_oss_out
_oss_next:
	addq.l	#1,a0
	bra.s	_AtapiSkipSpace
_oss_out:
	rts

; ATAPI_SPEED; HANDLER_ATAPI, DOSTYPE_ATAPI and the other per-filesystem keys
; come from the binding table, ATAPI being one of its names.
_AtapiSpeedPrefs:
	lea	_atapi_speedkey(pc),a1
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
_atapi_speedkey:
	dc.b	"ATAPI_SPEED",0
	even

; One byte of policy needs no snapshot: a byte write is indivisible, so the
; unit task can never read half of it. What it still needs is to know what it
; last acted on, or a setting that changed and changed back would tear down a
; mounted medium for nothing.
_AtapiApplyPrefs:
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
_AtapiTakePending:
	move.b	CFD_AtapiOn(a4),d0
	cmp.b	CFU_AtapiOnSeen(a3),d0
	beq.s	_otp_same
	move.b	d0,CFU_AtapiOnSeen(a3)
	moveq.l	#1,d0
	rts
_otp_same:
	moveq.l	#0,d0
	rts


_AtapiReprobe:
	bsr	_AtapiTakePending
	tst.l	d0
	beq.w	_t_check		;the event was cancelled: touch nothing,
					;least of all a mounted optical medium
	tst.b	CFU_Optical(a3)
	bne.s	_orp_card		;a live optical unit: cycle it
	tst.b	CFU_AtapiRefused(a3)
	beq.w	_t_check		;an ATA card, an empty slot or a card we
					;cannot drive: the setting changes nothing
_orp_card:
	clr.b	CFU_AtapiRefused(a3)
	clr.b	CFU_Optical(a3)
	clr.b	CFU_AtapiChanged(a3)
	clr.w	CFU_PLength(a3)
	clr.l	CFU_DriveSize(a3)
	clr.l	CFU_IDEAddr(a3)
	bsr	NotifyClients
	bsr	_MountAgentSignal
	bsr	_AtapiTimerStop
	moveq.l	#CARDF_REMOVEHANDLE,d0
	lea	CFU_CardHandle(a3),a1
	CALLCARD ReleaseCard
;-- flags change only while the handle is deregistered. AROS queues a handle
;   only with DELAYOWNERSHIP, so the card comes back as an insertion
	move.b	#CARDF_DELAYOWNERSHIP,CFU_CardHandle+CAH_CardFlags(a3)
	lea	CFU_CardHandle(a3),a1
	CALLCARD OwnCard
	bra.w	_t_check

; d0 = taskfile register 0..7, d1.b = value for writes. Scratch a0.
_AtapiRegAddress:
	tst.b	CFU_AtapiBound(a3)
	beq.s	_ora_missing
	tst.l	CFU_IDEAddr(a3)
	beq.s	_ora_missing
	move.l	CFU_IDEAddr(a3),a0
	btst	#0,d0
	beq.s	_ora_even
	tst.b	CFU_AtapiOddLane(a3)
	beq.s	_ora_even		;the card speaks 8 bits: address it directly
	and.w	#$fffe,d0		;else reach it by the even offset below,
	add.l	#$10000,a0		;through the window
_ora_even:
	add.w	d0,a0
	rts
_ora_missing:
	sub.l	a0,a0
	rts
_AtapiWriteReg:
	bsr.s	_AtapiRegAddress
	move.l	a0,d0
	beq.s	_owr_out
	move.b	d1,(a0)
_owr_out:
	rts
_AtapiReadReg:
	bsr.s	_AtapiRegAddress
	move.l	a0,d0
	beq.s	_orr_missing
	moveq.l	#0,d0
	move.b	(a0),d0
	rts
_orr_missing:
	moveq	#-1,d0
	rts

_AtapiTimerStop:
	lea	CFU_TimeReq(a3),a1
	CALLEXEC _AbortIO
	lea	CFU_TimeReq(a3),a1
	CALLEXEC WaitIO
	move.b	#IOF_QUICK,CFU_TimeReq+IO_Flags(a3)
	rts
; A drive powered a moment ago is still spinning up; ATA/ATAPI allows it this
; long to report ready, and card removal still aborts the wait early.
_AtapiIdentDeadline:
	bsr	_AtapiTimerStop
	moveq.l	#31,d0
	bra.s	_AtapiTimer
_AtapiDeadline:
	bsr	_AtapiTimerStop
	moveq.l	#5,d0			;five seconds per phase
	bra.s	_AtapiTimer
_AtapiPollTimer:
	bsr	_AtapiTimerStop
	moveq.l	#1,d0
_AtapiTimer:
	lea	CFU_TimeReq(a3),a1
	move.w	#TR_ADDREQUEST,IO_Command(a1)
	move.l	d0,TR_Seconds(a1)
	clr.l	TR_Micros(a1)
	CALLEXEC SendIO
	rts

; d0 = nonbusy status, -1 = deadline/removal. Timer stays live across phases.
_AtapiWait:
	btst.b	#GAYLE_CCDET,GAYLE_STATUS
	beq.s	_ow_fail
	btst	#0,CFU_EventFlags(a3)
	bne.s	_ow_fail
	lea	CFU_TimeReq(a3),a1
	CALLEXEC CheckIO
	tst.l	d0
	bne.s	_ow_fail
	moveq.l	#7,d0
	bsr	_AtapiReadReg
	move.b	d0,CFU_IDEStatus(a3)
	btst	#7,d0
	bne.s	_AtapiWait
	rts
_ow_fail:
	moveq.l	#-1,d0
	rts

; Exact CIS already checked. Out: d0 = identified CD/DVD (media optional).
_AtapiIdentify:
	movem.l	d2-d7/a2/a6,-(sp)
	move.b	#1,CFU_AtapiStage(a3)
	bsr	_AtapiTimerStop
	lea	CFU_CardHandle(a3),a1
	CALLCARD BeginCardAccess	;the writes below configure the card, so
	tst.l	d0			;verify ownership before the first one
	beq.w	_oi_fail
	move.l	CFU_AttrPtr(a3),a0
	moveq.l	#0,d0
	move.w	CFU_AtapiCfgBase(a3),d0	;TPCC_RADR, the mapped attribute offset
	add.l	d0,a0
	move.l	a0,CFU_ConfigAddr(a3)
	move.b	#0,6(a0)		;socket/copy
	nop
	move.b	#$0f,4(a0)		;status acknowledge
	nop
	move.b	#0,2(a0)		;16-bit mode
	nop
	move.b	CFU_AtapiCfgIndex(a3),d0	;the entry the card offered us, with the
	or.b	#$40,d0			;level-mode bit the COR wants
	move.b	d0,(a0)
	bsr	Wait40
	move.l	CFU_IOPtr(a3),a0
	moveq.l	#0,d0
	move.w	CFU_AtapiIoBase(a3),d0	;bases are unsigned words
	add.l	d0,a0
	move.l	a0,CFU_IDEAddr(a3)
	move.l	CFU_IOPtr(a3),a0
	move.w	CFU_AtapiCtlBase(a3),d0
	add.l	d0,a0
	move.l	a0,CFU_AtapiControl(a3)
	lea	CFU_CardHandle(a3),a2
	moveq.l	#0,d0
	move.w	CFD_AtapiSpeed(a4),d0	;ATAPI_SPEED when prefs named one
	bne.s	_oi_speed
	move.w	#ATAPI_TIMING,d0
_oi_speed:
	move.l	a2,a1
	CALLCARD CardAccessSpeed
	bsr	ConfigureHBA
	move.l	CFU_AtapiControl(a3),a0
	move.b	#2,(a0)			;nIEN: poll instead of acknowledging IRQs
	move.b	#1,CFU_Optical(a3)
	clr.b	CFU_ReceiveMode(a3)
	clr.b	CFU_AtapiChanged(a3)
	bsr	_AtapiReportProbe
	ifd	ATAPI_TRACE
	bsr	_AtapiDumpRegs
	endc
	bsr	_AtapiIdentDeadline
	move.b	#2,CFU_AtapiStage(a3)
	moveq.l	#6,d0
	move.l	#$a0,d1
	bsr	_AtapiWriteReg
	bsr	_AtapiWait
	tst.l	d0
	bmi.w	_oi_stopfail
	move.b	#3,CFU_AtapiStage(a3)
	moveq.l	#7,d0
	move.l	#$a1,d1
	bsr	_AtapiWriteReg
_oi_drq:
	bsr	_AtapiWait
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
	move.b	#4,CFU_AtapiStage(a3)
	bsr	_AtapiWait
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
	bsr	_AtapiTimerStop
	lea	CFU_CardHandle(a3),a1
	CALLCARD EndCardAccess
	move.b	#5,CFU_AtapiStage(a3)
	moveq.l	#$12,d0
	moveq.l	#36,d1
	bsr	_AtapiInternal
	tst.l	d0
	bne.s	_oi_fail
	cmp.l	#36,CFU_AtapiReq+SCSI_Actual(a3)
	bne.s	_oi_fail
	cmp.b	#5,CFU_AtapiData(a3)
	bne.s	_oi_fail
	btst	#7,CFU_AtapiData+1(a3)
	beq.s	_oi_fail
	move.l	#2048,CFU_BlockSize(a3)
	move.w	#11,CFU_BlockShift(a3)
	clr.l	CFU_DriveSize(a3)
	bsr	_AtapiRefresh
	move.l	d0,CFU_DriveSize(a3)
	bsr	_AtapiPollTimer
	bsr	_AtapiReportReady
	moveq.l	#1,d0
	bra.s	_oi_out
_oi_stopfail:
	bsr	_AtapiTimerStop
	lea	CFU_CardHandle(a3),a1
	CALLCARD EndCardAccess
_oi_fail:
	bsr	_AtapiTimerStop		;a command may have started the idle poll
	bsr	_AtapiReportFailure
	clr.b	CFU_Optical(a3)
	clr.w	CFU_PLength(a3)
	clr.l	CFU_DriveSize(a3)
	clr.l	CFU_IDEAddr(a3)
	moveq.l	#0,d0
_oi_out:
	movem.l	(sp)+,d2-d7/a2/a6
	rts

; Public SCSICmd: validate, execute, autosense without replacing caller status.
;
; Input:
;   a0 = &SCSICmd
;   a3 = CFU pointer
;
; Output:
;   d0 = IOERR_BADLENGTH for a SCSICmd that fails validation, else the
;        _AtapiRaw result
;   SCSI_Actual, SCSI_CmdActual, SCSI_Status, SCSI_SenseActual cleared,
;        then set by _AtapiRaw and the sense copy
;   CFU_IDESense, CFU_IDEAsc cleared, then set by _AtapiRaw and step 5
;
; Flow:
;   1. Return IOERR_BADLENGTH unless SCSI_CmdLength is 6..CFU_PLength,
;      SCSI_Command is non-NULL and SCSI_Length is not negative; a
;      non-zero SCSI_Length also needs a SCSI_Data that is non-NULL and
;      does not wrap
;   2. Run the command with _AtapiRaw
;   3. Go to 7 unless SCSI_Status = 2, SCSIF_AUTOSENSE is set and the
;      opcode is not REQUEST SENSE ($03)
;   4. REQUEST SENSE, 18 bytes; go to 7 if it fails
;   5. Reply of 14 bytes or more, current fixed format ($70/$F0) and
;      additional length 6 or more: CFU_IDESense = sense key,
;      CFU_IDEAsc = ASC; for sense key 6, ASC $28 sets CFU_AtapiChanged
;      and ASC $29 restores its value from before step 2
;   6. Copy min(reply length, SCSI_SenseLength) bytes to a non-NULL
;      SCSI_SenseData that does not wrap; SCSI_SenseActual = that count
;   7. d0 = the step 2 result
;
_AtapiPacket:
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
	move.b	CFU_AtapiChanged(a3),d6
	move.l	d6,-(sp)		;_AtapiRaw uses d6 for remaining bytes
	bsr	_AtapiRaw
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
	bsr	_AtapiInternal
	move.l	(sp)+,a5
	tst.l	d0
	bne.w	_op_result
	cmp.l	#14,CFU_AtapiReq+SCSI_Actual(a3)
	blo.s	_op_sensecopy		;short replies still belong to the caller
;-- Only current fixed-format sense authorizes a retry. Preserve other
;   response formats for the caller without decoding them as fixed format.
	move.b	CFU_AtapiData(a3),d0
	and.b	#$7f,d0
	cmp.b	#$70,d0
	bne.s	_op_sensecopy
	cmp.b	#6,CFU_AtapiData+7(a3)
	blo.s	_op_sensecopy		;ASC/ASCQ not declared in this response
	move.b	CFU_AtapiData+2(a3),d0
	and.b	#15,d0
	move.b	d0,CFU_IDESense(a3)
	move.b	CFU_AtapiData+12(a3),CFU_IDEAsc(a3)
;-- _AtapiRaw conservatively latches any unit attention. A confirmed reset
;   restores the earlier latch; it must not erase a pending media change.
	cmp.b	#6,d0
	bne.s	_op_sensecopy
	cmp.b	#$28,CFU_IDEAsc(a3)
	beq.s	_op_senseatt
	cmp.b	#$29,CFU_IDEAsc(a3)
	bne.s	_op_sensecopy
	move.b	d6,CFU_AtapiChanged(a3)
	bra.s	_op_sensecopy
_op_senseatt:
	move.b	#1,CFU_AtapiChanged(a3)
_op_sensecopy:
	btst	#1,SCSI_Flags(a5)
	beq.s	_op_result
	move.l	SCSI_SenseData(a5),d0
	beq.s	_op_result
	move.l	d0,a1
	move.l	CFU_AtapiReq+SCSI_Actual(a3),d1
	cmp.w	SCSI_SenseLength(a5),d1
	bls.s	_op_senselen
	move.w	SCSI_SenseLength(a5),d1
_op_senselen:
	add.l	d1,d0
	bcs.s	_op_result
	move.w	d1,SCSI_SenseActual(a5)
	lea	CFU_AtapiData(a3),a0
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

; a5 = validated SCSICmd. Polling PIO, a five-second deadline per phase.
;
; Input:
;   a3 = CFU pointer
;   a5 = &SCSICmd, checked by the caller
;
; Output:
;   d0 = 0
;        TDERR_DISKCHANGED: BeginCardAccess failed, or a wait failed with
;          no card detected
;        TDERR_NOTSPECIFIED: a wait failed (deadline or removal event)
;          with the card detected, or the drive broke the protocol
;        45 (HFERR_BadStatus): the drive set ERR; SCSI_Status = 2,
;          CFU_IDESense = sense key from the error register
;   SCSI_Actual += bytes moved (not cleared here)
;   SCSI_CmdActual = SCSI_CmdLength when the drive asks for the CDB
;   CFU_AtapiChanged = 1 on sense key 6 and after _AtapiRecover resets
;
; Flow:
;   1. Arm the deadline; BeginCardAccess, on failure go to 7
;   2. Wait for not busy with DRQ clear; write features 0 (PIO), byte
;      count $8000 and PACKET ($A0)
;   3. Wait for DRQ with interrupt reason CoD; write the CDB as words,
;      zero padded to CFU_PLength bytes
;   4. Each data phase: interrupt reason must match SCSIF_READ, byte
;      count non-zero and within what is left of SCSI_Length; move the
;      bytes, reload ATAPI_LOOKS, rearm the deadline
;   5. DRQ clear with fewer than SCSI_Length bytes moved: wait again, up
;      to ATAPI_LOOKS times; then interrupt reason must be CoD+IO
;   6. Any error but 45: _AtapiRecover (SRST unless the card is gone or
;      a removal event is pending)
;   7. EndCardAccess if access was granted, stop the deadline, start the
;      idle poll timer when CFU_Optical is set
;
; Notes:
;   - Saves no registers: d1-d4, d6, a0-a2 and a6 change
;
_AtapiRaw:
	move.l	SCSI_Data(a5),a2
	move.l	SCSI_Length(a5),d6
	move.b	#ATAPI_LOOKS,CFU_AtapiLooks(a3)
	bsr	_AtapiDeadline
	lea	CFU_CardHandle(a3),a1
	CALLCARD BeginCardAccess
	tst.l	d0
	beq.w	_or_noaccess
	bsr	_AtapiWait
	tst.l	d0
	bmi.w	_or_timeout
	btst	#3,d0
	bne.w	_or_error
	moveq.l	#1,d0
	moveq.l	#0,d1
	bsr	_AtapiWriteReg		;features: PIO
	moveq.l	#4,d0
	moveq.l	#0,d1
	bsr	_AtapiWriteReg
	moveq.l	#5,d0
	moveq.l	#$80,d1		;32768-byte phase limit
	bsr	_AtapiWriteReg
	moveq.l	#7,d0
	move.l	#$a0,d1
	bsr	_AtapiWriteReg
_or_cdbwait:
	bsr	_AtapiWait
	tst.l	d0
	bmi.w	_or_timeout
	btst	#0,d0
	bne.w	_or_error
	btst	#3,d0
	beq.s	_or_cdbwait
	moveq.l	#2,d0
	bsr	_AtapiReadReg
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
	bsr	_AtapiWait
	tst.l	d0
	bmi.w	_or_timeout
	btst	#0,d0
	bne.w	_or_error
	btst	#3,d0
	beq.w	_or_complete
	moveq.l	#2,d0
	bsr	_AtapiReadReg
	and.b	#3,d0
	moveq.l	#0,d1
	btst	#0,SCSI_Flags(a5)
	beq.s	_or_direction
	moveq.l	#2,d1
_or_direction:
	cmp.b	d1,d0
	bne.w	_or_error
	moveq.l	#5,d0
	bsr	_AtapiReadReg
	move.w	d0,d2
	lsl.w	#8,d2
	moveq.l	#4,d0
	bsr	_AtapiReadReg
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
	move.b	#ATAPI_LOOKS,CFU_AtapiLooks(a3)	;data moved: the drive is alive
	bsr	_AtapiDeadline		;and the next phase gets its own deadline
	bra.w	_or_phase
_or_complete:
;-- Measured drives can lag before or between bursts. Recheck briefly,
;   bounded by the phase deadline; legitimate short replies still complete.
	move.l	SCSI_Actual(a5),d0
	cmp.l	SCSI_Length(a5),d0
	bhs.s	_or_cstatus
	tst.b	CFU_AtapiLooks(a3)
	beq.s	_or_cstatus
	subq.b	#1,CFU_AtapiLooks(a3)
	bra.w	_or_phase
_or_cstatus:
	moveq.l	#2,d0
	bsr	_AtapiReadReg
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
	bsr	_AtapiReadReg
	lsr.b	#4,d0
	move.b	d0,CFU_IDESense(a3)
	cmp.b	#6,d0
	bne.s	_or_sensekey
	move.b	#1,CFU_AtapiChanged(a3)
_or_sensekey:
	move.b	#2,SCSI_Status(a5)
	moveq.l	#45,d4
_or_stop:
	tst.l	d4
	beq.s	_or_endaccess
	cmp.l	#45,d4
	beq.s	_or_endaccess
	bsr	_AtapiRecover
_or_endaccess:
	lea	CFU_CardHandle(a3),a1
	CALLCARD EndCardAccess
	bra.s	_or_timerstop
_or_noaccess:
	moveq.l	#TDERR_DISKCHANGED,d4
_or_timerstop:
	bsr	_AtapiTimerStop
	tst.b	CFU_Optical(a3)
	beq.s	_or_ret
	bsr	_AtapiPollTimer		;the idle poll waits a second after a command
_or_ret:
	move.l	d4,d0
	rts

; Abort an incomplete phase without touching a removed card.
_AtapiRecover:
	btst.b	#GAYLE_CCDET,GAYLE_STATUS
	beq.s	_ore_out
	btst	#0,CFU_EventFlags(a3)
	bne.s	_ore_out
	move.l	CFU_AtapiControl(a3),a0
	move.b	#6,(a0)		;SRST + nIEN
	moveq.l	#9,d0
_ore_delay:
	tst.b	A_Pb
	dbf	d0,_ore_delay
	move.b	#2,(a0)
	move.b	#1,CFU_AtapiChanged(a3)
_ore_out:
	rts

; d0 = opcode, d1 = allocation length (0/8/18/36). Does not autosense.
_AtapiInternal:
	movem.l	d2-d7/a2/a5-a6,-(sp)
	move.l	d0,d2
	move.l	d1,d3
	lea	CFU_AtapiCmd(a3),a0
	moveq.l	#0,d0
	move.l	d0,(a0)+
	move.l	d0,(a0)+
	move.l	d0,(a0)+
	move.l	d0,(a0)
	lea	CFU_AtapiReq(a3),a5
	lea	CFU_AtapiData(a3),a0
	move.l	a0,SCSI_Data(a5)
	move.l	d3,SCSI_Length(a5)
	clr.l	SCSI_Actual(a5)
	lea	CFU_AtapiCmd(a3),a0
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
	bsr	_AtapiRaw
	movem.l	(sp)+,d2-d7/a2/a5-a6
	rts

; Refresh capacity; UA is latched independently of capacity equality.
;
; Input:
;   a3 = CFU pointer
;
; Output:
;   d0 = blocks (last LBA + 1), or 0 when there is no usable medium
;   CFU_AtapiChanged = 1 when REQUEST SENSE reports sense key 6, also
;        set by _AtapiRaw
;
; Flow:
;   1. TEST UNIT READY; on success go to 3
;   2. REQUEST SENSE, 18 bytes; return 0 unless it succeeds with 14 bytes
;      or more of current fixed-format sense ($70/$F0) with sense key 6,
;      then set CFU_AtapiChanged
;   3. CFU_AtapiChanged clear and CFU_DriveSize non-zero: return
;      CFU_DriveSize
;   4. READ CAPACITY ($25); return 0 unless it succeeds with 8 bytes, a
;      block length of 2048 and a last LBA other than $FFFFFFFF
;
_AtapiRefresh:
	movem.l	d2-d7/a2/a5-a6,-(sp)
	moveq.l	#0,d0			;TEST UNIT READY
	moveq.l	#0,d1
	bsr	_AtapiInternal
	tst.l	d0
	beq.s	_orf_capacity
	moveq.l	#3,d0
	moveq.l	#18,d1
	bsr	_AtapiInternal
	tst.l	d0
	bne.s	_orf_absent
	cmp.l	#14,CFU_AtapiReq+SCSI_Actual(a3)
	blo.s	_orf_absent
	move.b	CFU_AtapiData(a3),d0
	and.b	#$7f,d0
	cmp.b	#$70,d0		;only current fixed sense carries this key
	bne.s	_orf_absent
	move.b	CFU_AtapiData+2(a3),d0
	and.b	#15,d0
	cmp.b	#6,d0
	bne.s	_orf_absent
	move.b	#1,CFU_AtapiChanged(a3)
_orf_capacity:
	tst.b	CFU_AtapiChanged(a3)
	bne.s	_orf_readcap
	move.l	CFU_DriveSize(a3),d0
	bne.s	_orf_out			;idle poll needs only TEST UNIT READY
_orf_readcap:
	moveq.l	#$25,d0
	moveq.l	#8,d1
	bsr	_AtapiInternal
	tst.l	d0
	bne.s	_orf_absent
	cmp.l	#8,CFU_AtapiReq+SCSI_Actual(a3)
	bne.s	_orf_absent
	cmp.l	#2048,CFU_AtapiData+4(a3)
	bne.s	_orf_absent
	move.l	CFU_AtapiData(a3),d0
	addq.l	#1,d0
	beq.s	_orf_absent
	bra.s	_orf_out
_orf_absent:
	moveq.l	#0,d0
_orf_out:
	movem.l	(sp)+,d2-d7/a2/a5-a6
	rts

_AtapiPoll:
	lea	CFU_TimeReq(a3),a1
	CALLEXEC CheckIO
	tst.l	d0
	beq.s	_opl_out
	bsr	_AtapiTimerStop
	bsr	_AtapiRefresh
	move.l	CFU_DriveSize(a3),d1
	move.l	d0,CFU_DriveSize(a3)
	cmp.l	d0,d1
	bne.s	_opl_changed
	tst.b	CFU_AtapiChanged(a3)
	beq.s	_opl_timer
_opl_changed:
	clr.b	CFU_AtapiChanged(a3)
	bsr	NotifyClients
	bsr	_MountAgentSignal
_opl_timer:
	bsr	_AtapiPollTimer
_opl_out:
	rts

	include	"cfd_atapi_debug.i"

; Append the four ATAPI bytes: bound unit, optical unit identified, setting,
; and what the wiring in the slot is.
;
; Input:
;   a0 = byte 12 of the CFD_GETCONFIG structure being built
;   a3 = CFU pointer
;
; Output:
;   a0 advanced by 4, d0 kept
;   12 = 1 when CFU_AtapiBound is set, else 0
;   13 = CFU_Optical
;   14 = 1 when CFD_AtapiOn is set, else 0
;   15 = 0 when CFU_AtapiJudged is clear, 1 when CFU_AtapiCfgBase,
;        CFU_AtapiIoBase and CFU_AtapiCtlBase are all non-zero, else 2
;
_AtapiConfig:
	move.l	d0,-(sp)
	moveq.l	#0,d0
	tst.b	CFU_AtapiBound(a3)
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
	moveq.l	#0,d0
	tst.b	CFU_AtapiJudged(a3)
	beq.s	_ocf_wire		;the ATA gate took it, or no card
	moveq.l	#1,d0
	tst.w	CFU_AtapiCfgBase(a3)
	beq.s	_ocf_notours
	tst.w	CFU_AtapiIoBase(a3)
	beq.s	_ocf_notours
	tst.w	CFU_AtapiCtlBase(a3)
	bne.s	_ocf_wire
_ocf_notours:
	moveq.l	#2,d0			;an entry we cannot drive
_ocf_wire:
	move.b	d0,(a0)+		;15: 0 not judged, 1 supported, 2 unsupported
	move.l	(sp)+,d0
	rts

; Trackdisk byte addressing must not truncate offsets or wrap READ(10) LBAs.
; Read 2048-byte blocks from the optical medium at a 64-bit byte offset
;
; Input:
;   a2 = &IORequest, IO_Actual = offset bits 63-32, IO_Offset = offset
;        bits 31-0, IO_Length = bytes, IO_Data = buffer
;   a3 = CFU pointer
;
; Output:
;   d0 = 0, IOERR_BADLENGTH, TDERR_DISKCHANGED or CFU_IOErr
;   IO_Actual = blocks read * 2048, 0 when nothing was read
;
; Flow:
;   1. IO_Length 0: return 0
;   2. IOERR_BADLENGTH when the offset or IO_Length is not a multiple of
;      2048, the offset is 2^43 or more, or IO_Data is NULL or
;      IO_Data + IO_Length wraps
;   3. Last block past CFU_DriveSize or wrapping: TDERR_DISKCHANGED when
;      CFU_DriveSize is 0, else IOERR_BADLENGTH
;   4. _ReadBlocks; d0 = CFU_IOErr
;
_AtapiRead64:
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
