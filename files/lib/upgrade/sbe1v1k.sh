# SBE1V1K recovery geometry is expressed in 512-byte sectors, as in Linux sysfs.
# Both stage 1 and the RAM filesystem source /lib/upgrade/*.sh.
sbe1v1k_inventory() {
	local entry dev line label start size
	for entry in /sys/class/block/*/uevent; do
		[ -r "$entry" ] || return 1
		dev=${entry%/uevent}
		label=
		while IFS= read -r line; do
			case "$line" in PARTNAME=*) label=${line#PARTNAME=} ;; esac
		done < "$entry"
		case "$label" in
			0:HLOS|0:HLOS_1|rootfs|rootfs_data|kernel|chainloader|rsvd_2) ;;
			*) continue ;;
		esac
		read -r start < "$dev/start" && read -r size < "$dev/size" || return 1
		printf '%s %s %s %s\n' "${dev##*/}" "$label" "$start" "$size"
	done
}

sbe1v1k_layout() {
	local table root
	table=$(sbe1v1k_inventory) || return 1
	root=$(cmdline_get_var root)
	printf '%s\n' "$table" | awk -v root="$root" '
		function part(label, n, start, size) {
			return count[label] == 1 && dev[label] == "mmcblk0p" n &&
				lba[label] == start && sectors[label] == size
		}
		$2 == "rootfs" { roots++ }
		$1 ~ /^mmcblk0p[0-9]+$/ {
			count[$2]++; dev[$2]=$1; lba[$2]=$3; sectors[$2]=$4
		}
		END {
			if (!part("0:HLOS",25,81954,14336) || !part("0:HLOS_1",26,96290,14336)) exit 1
			if (root != "/dev/" dev["rootfs"] && !(root == "PARTLABEL=rootfs" && roots == 1)) exit 1
			if (!count["kernel"] && !count["chainloader"] &&
			    part("rootfs",27,110626,249856) && part("rootfs_data",29,610338,1048576) &&
			    part("rsvd_2",40,5201954,65536)) print "mainline"
			else if (part("chainloader",27,110626,8192) && part("kernel",28,118818,65536) &&
			         part("rootfs",29,184354,2097152) && sectors["rootfs_data"] + 0 >= 1048576 &&
			         part("rootfs_data",30,2281506,sectors["rootfs_data"])) print "large"
			else exit 1
		}'
}

sbe1v1k_block_node() {
	[ -b "/dev/$1" ]
}

sbe1v1k_bytes() {
	hexdump -v -s "$2" -n "$3" -e '1/1 "%u\n"' "$1"
}

sbe1v1k_zeroes() {
	# hexdump seeks to the offset and folds repeated bytes. The final address
	# proves the entire requested range was readable, including after a short read.
	hexdump -s "$2" -n "$3" -e '1/1 "%02x\n"' -e '"end %_Ad\n"' "$1" |
		awk -v end="$(( $2 + $3 ))" '
			$0=="00" { zero=1; next }
			$0=="*" && zero { next }
			$1=="end" && $2==end { complete=1; next }
			{ bad=1 }
			END {exit !(zero && complete && !bad)}'
}

# Accept the literal USTAR header the destructive tar reader will see. Refuse
# extensions and links, which can change a later member name or its meaning.
sbe1v1k_member_size() {
	sbe1v1k_bytes "$1" "$2" 512 | awk -v name="$3" -v kind="$4" '
		{ b[NR-1]=$1; sum += (NR >= 149 && NR <= 156 ? 32 : $1) }
		function field(i, n,    end, s) {
			end=i+n
			while (i<end && b[i]) s=s sprintf("%c",b[i++])
			while (i<end) if (b[i++]) return "?"
			return s
		}
		function octal(i,n,   s,j,v) {
			s=field(i,n); sub(/ +$/, "", s)
			if (s !~ /^[0-7]+$/) return -1
			for (j=1;j<=length(s);j++) v=8*v+substr(s,j,1)
			return v
		}
		END {
			if (NR!=512 || field(0,100)!=name || field(157,100)!="") exit 1
			if (b[156]!=kind && !(kind==48 && b[156]==0)) exit 1
			posix=(b[262]==0 && b[263]==48 && b[264]==48)
			gnu=(b[262]==32 && b[263]==32 && b[264]==0)
			if (field(257,5)!="ustar" || !(posix || gnu) || field(345,155)!="") exit 1
			# The checksum field convention is six octal digits, NUL, space.
			if (b[155]==32) b[155]=0
			if (octal(148,8)!=sum) exit 1
			size=octal(124,12)
			if (size<0 || size>1073741824) exit 1
			printf "%.0f\n", size
		}'
}

sbe1v1k_payload() {
	# CI verifies the complete FIT and its selected kernel. Here the device
	# checks magic and declared sizes before invoking its existing eMMC writer.
	local len="$4"
	case "$3" in
		CONTROL) [ "$len" -le 255 ] || return 1 ;;
		kernel) [ "$len" -ge 40 ] || return 1; len=40 ;;
		root) [ "$len" -ge 96 ] || return 1; len=96 ;;
	esac
	sbe1v1k_bytes "$1" "$2" "$len" | awk -v kind="$3" -v size="$4" -v layout="$5" -v len="$len" '
		{ b[NR-1]=$1 }
		function big(i) { return ((b[i]*256+b[i+1])*256+b[i+2])*256+b[i+3] }
		END {
			if (NR!=len) exit 1
			if (kind=="CONTROL") {
				for (i=0;i<len || (i==len && line!="");i++) {
					if (i==len || b[i]==10) {
						if (line=="BOARD=askey_sbe1v1k") board++
						else if (line=="SBE1V1K_LAYOUT=" layout) marker++
						else exit 1
						line=""
					} else {
						if (b[i]<32 || b[i]>126) exit 1
						line=line sprintf("%c",b[i])
					}
				}
				exit !(board==1 && marker<=1 && line=="")
			}
			if (kind=="kernel") exit !(big(0)==3490578157 && big(4)>=40 && big(4)<=size)
			used=0
			for (i=47;i>=40;i--) used=used*256+b[i]
			exit !(big(0)==1752396147 && b[28]==4 && !b[29] && !b[30] && !b[31] && used>=96 && used<=size)
		}'
}

# Verify any OpenWrt metadata/signature trailers with fwtool. What remains
# after the last member must be whole, zero-filled tar end/padding blocks.
sbe1v1k_tail() {
	local image="$1" offset="$2" end="$3" trailer size metadata=0 signature=0
	while [ "$((end - offset))" -ge 1040 ]; do
		trailer=$(hexdump -v -s "$((end - 16))" -n 16 -e '1/1 "%02x"' "$image") || return 1
		case "$trailer" in
			46577830????????????????????????) ;;
			*) break ;;
		esac
		size=$((0x${trailer#????????????????????????}))
		[ "$size" -le "$((end - offset - 1024))" ] || return 1
		end=$((end - size))
		case "$trailer" in
			46577830????????00000000????????)
				[ "$signature" -eq 0 ] && [ "$metadata" -eq 0 ] || return 1
				[ "$size" -ge 16 ] && [ "$size" -le 1040 ] || return 1
				signature=1 ;;
			46577830????????01000000????????)
				[ "$metadata" -eq 0 ] || return 1
				# Metadata has an 8-byte header followed by up to 30 KiB.
				[ "$size" -ge 24 ] && [ "$size" -le 30744 ] || return 1
				sbe1v1k_zeroes "$image" "$end" 4 || return 1
				metadata=1 ;;
			*) return 1 ;;
		esac
	done
	size=$((end - offset))
	[ "$size" -ge 1024 ] && [ "$((size % 512))" -eq 0 ] || return 1
	sbe1v1k_zeroes "$image" "$offset" "$size" || return 1
	# Only invoke fwtool after validating the complete trailer chain and framing.
	if [ "$signature" -eq 1 ]; then fwtool -q -s /dev/null "$image" || return 1; fi
	if [ "$metadata" -eq 1 ]; then fwtool -q -i /dev/null "$image" || return 1; fi
	return 0
}

sbe1v1k_check_tar() {
	local image="$1" layout="$2" max_kernel="$3" max_root="$4" max_image="$5"
	local dir=sysupgrade-askey_sbe1v1k entry size total offset=0 padding type limit
	[ -f "$image" ] || return 1
	total=$(wc -c < "$image") || return 1
	[ "$total" -le "$max_image" ] || return 1
	for entry in '' CONTROL kernel root; do
		type=48
		case "$entry" in
			'') type=53; limit=0 ;;
			CONTROL) limit=255 ;;
			kernel) limit=$max_kernel ;;
			root) limit=$max_root ;;
		esac
		size=$(sbe1v1k_member_size "$image" "$offset" "$dir/$entry" "$type") || return 1
		[ "$size" -le "$limit" ] || { echo "SBE1V1K $layout: $entry exceeds $limit bytes" >&2; return 1; }
		offset=$((offset + 512))
		padding=$(( (512 - size % 512) % 512 ))
		[ "$((offset + size + padding))" -le "$total" ] || return 1
		if [ -n "$entry" ]; then
			sbe1v1k_payload "$image" "$offset" "$entry" "$size" "$layout" || return 1
		fi
		offset=$((offset + size))
		if [ "$padding" -gt 0 ]; then
			sbe1v1k_zeroes "$image" "$offset" "$padding" || return 1
		fi
		offset=$((offset + padding))
	done
	sbe1v1k_tail "$image" "$offset" "$total"
}

sbe1v1k_preflight() {
	local layout kernel root data label kernel_limit root_limit upload_limit
	layout=$(sbe1v1k_layout) || {
		echo "SBE1V1K: unknown eMMC geometry or boot root" >&2
		return 1
	}
	case "$layout" in
		mainline)
			kernel=mmcblk0p25; root=mmcblk0p27; data=mmcblk0p29; label=0:HLOS
			kernel_limit=7340032; root_limit=127926272; upload_limit=135266304 ;;
		large)
			kernel=mmcblk0p28; root=mmcblk0p29; data=mmcblk0p30; label=kernel
			kernel_limit=33554432; root_limit=1073741824; upload_limit=1073741824 ;;
		*) return 1 ;;
	esac
	sbe1v1k_block_node "$kernel" && sbe1v1k_block_node "$root" && sbe1v1k_block_node "$data" || return 1
	sbe1v1k_check_tar "$1" "$layout" "$kernel_limit" "$root_limit" "$upload_limit" || {
		echo "SBE1V1K: invalid or oversized sysupgrade tar for $layout" >&2
		return 1
	}

	# Pin every device consumed by emmc_upgrade_tar and emmc_copy_config.
	CI_ROOTDEV=mmcblk0
	CI_KERNPART="$label"; CI_ROOTPART=rootfs; CI_DATAPART=rootfs_data
	EMMC_KERN_DEV="/dev/$kernel"; EMMC_ROOT_DEV="/dev/$root"; EMMC_DATA_DEV="/dev/$data"
	unset CI_DTBPART EMMC_DTB_DEV
}

sbe1v1k_do_upgrade() {
	sbe1v1k_preflight "$1" || return 1
	# The upstream dispatcher expands the single tar argument unquoted.
	# Keep the validated filename intact. Config backup uses the pinned data
	# device in the parent shell, independent of the writer's block counters.
	( set -f; IFS=; emmc_do_upgrade "$1" )
}
