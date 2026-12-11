; Normal DEBUG reports acceptance or a failed identify stage.
; ATAPI_TRACE adds read-only bus diagnostics. All wrappers preserve registers.
_OptReportProbe:
	ifd	DEBUG
	movem.l	d0-d1/a0-a1/a6,-(sp)
;-- what the CIS said, so one log from an unknown adapter is enough to tell
;   whether we could drive it
	DBGMSG	_opt_dbg_probe
	move.w	CFU_OptCfgBase(a3),d0
	bsr	_DebugHexWord
	DBGCHR	' '
	move.w	CFU_OptIoBase(a3),d0
	bsr	_DebugHexWord
	DBGCHR	' '
	move.w	CFU_OptCtlBase(a3),d0
	bsr	_DebugHexWord
	DBGMSG	_opt_dbg_index
	moveq.l	#0,d0
	move.b	CFU_OptCfgIndex(a3),d0
	bsr	_DebugDecimal32
	bsr	_DebugNewline
	movem.l	(sp)+,d0-d1/a0-a1/a6
	endc
	rts
_OptReportReady:
	ifd	DEBUG
	movem.l	d0-d1/a0-a1/a6,-(sp)
	DBGMSG	_opt_dbg_ready
	move.l	CFU_DriveSize(a3),d0
	bsr	_DebugDecimal32
	bsr	_DebugNewline
	movem.l	(sp)+,d0-d1/a0-a1/a6
	endc
	rts
_OptReportFailure:
	ifd	DEBUG
	movem.l	d0-d1/a0-a1/a6,-(sp)
	DBGMSG	_opt_dbg_fail
	moveq	#0,d0
	move.b	CFU_OptStage(a3),d0
	bsr	_DebugDecimal32
	DBGMSG	_opt_dbg_status
	move.b	CFU_IDEStatus(a3),d0
	bsr	_DebugHexByte
	bsr	_DebugNewline
	movem.l	(sp)+,d0-d1/a0-a1/a6
	endc
	rts
; The only way to be refused now is to be a drive we could drive with the
; setting off, so say that and nothing else.
_OptReportRefused:
	ifd	DEBUG
	movem.l	d0-d1/a0-a1/a6,-(sp)
	DBGMSG	_opt_dbg_refused
	movem.l	(sp)+,d0-d1/a0-a1/a6
	endc
	rts
; d2 = block the chunk started at, d4 = its sectors. Where a read gave up, and
; whether the drive complained or the transport did.
_OptReportReadFail:
	ifd	DEBUG
	movem.l	d0-d1/a0-a1/a6,-(sp)
	DBGMSG	_opt_dbg_readfail
	move.l	d2,d0
	bsr	_DebugDecimal32
	DBGCHR	'+'
	move.l	d4,d0
	bsr	_DebugDecimal32
	DBGMSG	_opt_dbg_key
	move.b	CFU_IDESense(a3),d0
	bsr	_DebugHexByte
	DBGCHR	'/'
	move.b	CFU_IDEAsc(a3),d0
	bsr	_DebugHexByte
	DBGMSG	_opt_dbg_status
	move.b	CFU_IDEStatus(a3),d0
	bsr	_DebugHexByte
	DBGMSG	_opt_dbg_got
	move.l	CFU_SCSIStruct+SCSI_Actual(a3),d0
	bsr	_DebugDecimal32
	DBGCHR	'/'
	move.l	CFU_SCSIStruct+SCSI_Length(a3),d0
	bsr	_DebugDecimal32
	DBGMSG	_opt_dbg_err
	moveq.l	#0,d0
	move.b	CFU_IOErr(a3),d0
	bsr	_DebugDecimal32
	bsr	_DebugNewline
	movem.l	(sp)+,d0-d1/a0-a1/a6
	endc
	rts
	ifd	ATAPI_TRACE
_OptDumpAttr:
	ifd	DEBUG
	DBG_ENTRY _oda_out,d0-d2/a0-a2/a6
	DBGMSG	_opt_dbg_attr
	move.l	CFU_AttrPtr(a3),d0
	bsr	_DebugHex
	move.l	CFU_AttrPtr(a3),a2
	moveq	#15,d2
_oda_byte:
	DBGCHR	' '
	move.b	(a2),d0
	bsr	_DebugHexByte
	addq.l	#2,a2
	dbf	d2,_oda_byte
	bsr	_DebugNewline
	DBG_EXIT d0-d2/a0-a2/a6
_oda_out:
	endc
	rts
_OptDumpRegs:
	ifd	DEBUG
	DBG_ENTRY _odr_out,d0-d2/a0-a2/a6
	move.l	CFU_IDEAddr(a3),a2
	addq.l	#2,a2			;skip the data FIFO
	moveq	#2,d2
_odr_pair:
	DBGMSG	_opt_dbg_regs
	move.l	a2,d0
	bsr	_DebugHex
	DBGCHR	' '
	move.b	(a2),d0
	bsr	_DebugHexByte
	DBGCHR	' '
	move.l	a2,a0
	add.l	#$10000,a0
	move.b	(a0),d0
	bsr	_DebugHexByte
	DBGCHR	' '
	move.w	(a2),d0
	bsr	_DebugHexWord
	bsr	_DebugNewline
	addq.l	#2,a2
	dbf	d2,_odr_pair
	DBG_EXIT d0-d2/a0-a2/a6
_odr_out:
	endc
	rts
	endc
	ifd	DEBUG
_opt_dbg_probe:
	dc.b	"[CFD] ATAPI cor/io/ctl ",0
_opt_dbg_index:
	dc.b	" index ",0
_opt_dbg_ready:
	dc.b	"[CFD] CD/DVD blocks (2048): ",0
_opt_dbg_fail:
	dc.b	"[CFD] ATAPI rejected, stage ",0
_opt_dbg_status:
	dc.b	" status=",0
_opt_dbg_refused:
	dc.b	"[CFD] ATAPI drive in the slot, the setting is off: card released",LF,0
_opt_dbg_readfail:
	dc.b	"[CFD] read gave up at ",0
_opt_dbg_key:
	dc.b	" sense ",0
_opt_dbg_got:
	dc.b	" got ",0
_opt_dbg_err:
	dc.b	" err ",0
	ifd	ATAPI_TRACE
_opt_dbg_attr:
	dc.b	"[CFD] ATAPI attr: ",0
_opt_dbg_regs:
	dc.b	"[CFD] ATAPI address byte/lane/word: ",0
	endc
	even
	endc
