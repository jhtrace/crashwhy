## Kernel crash triage: Linux 6.8.12, Kernel panic - not syncing: kernel: panic_on_warn set ...

Kernel log: `Kernel panic - not syncing: kernel: panic_on_warn set ...`
Panicking task: `segctord` (pid 397)

### Most likely cause
- Nothing conclusive was found automatically. Read the stacks below and the kernel log (`dmesg` in the debugger).

Your modules (debug info): nilfs2
Other modules (not yours, no debug info): 9p, 9pnet, 9pnet_fd, 9pnet_virtio, act_bpf, act_csum, act_gact, act_gate, act_mirred, act_pedit, act_skbedit, act_vlan, affs, atm, ax25, batman_adv, befs, bfs, blake2b_generic, bluetooth, bnep, bonding, bridge, btrfs, caif, caif_socket, can, can_bcm, can_dev, can_gw, can_isotp, can_j1939, can_raw, cdc_acm, cfg80211, chacha_x86_64, chnl_net, cls_basic, cls_bpf, cls_cgroup, cls_flow, cls_flower, cls_fw, cls_matchall, cls_route, cls_u32, configfs, cramfs, crc32_generic, crc_itu_t, crypto_user, curve25519_x86_64, cuse, dccp, dccp_ipv4, dccp_ipv6, diag, dummy_hcd, ebtables, ecc, ecdh_generic, efivarfs, efs, erofs, exfat, f2fs, fat, freevxfs, fuse, geneve, gfs2, hci, hci_vhci, hfs, hfsplus, hid_chicony, hid_generic, hid_lg_g15, hid_logitech, hid_multitouch, hid_ntrig, hid_samsung, hid_sony, hidp, hpfs, i2c_mux, ieee802154, ieee802154_socket, ip6_tables, ip6_udp_tunnel, ip6t_REJECT, ip6t_ipv6header, ip6table_filter, ip6table_mangle, ip_set, ip_set_bitmap_ip, ip_set_hash_ip, ip_set_hash_net, ip_set_list_set, ip_tables, ip_vs, ipt_REJECT, iptable_filter, iptable_mangle, iptable_nat, ipvlan, isofs, jfs, l2tp_core, libarc4, libchacha, libchacha20poly1305, libcomposite, libcurve25519, libcurve25519_generic, libpoly1305, llc, llc2, mac80211, mac80211_hwsim, mac802154, mac802154_hwsim, macsec, macvlan, minix, mpls_gso, msdos, nbd, nci, netdevsim, netfs, netrom, nf_dup_ipv4, nf_dup_ipv6, nf_log_syslog, nf_tables, nfc, nfc_digital, nfcsim, nft_compat, nft_ct, nft_hash, nft_limit, nft_quota, nft_tunnel, nlmon, nls_ucs2_utils, nsh, ntfs3, null_blk, ocfs2, ocfs2_dlm, ocfs2_dlmfs, ocfs2_nodemanager, ocfs2_stack_o2cb, ocfs2_stackglue, omfs, openvswitch, orangefs, overlay, p8022, phonet, pn_pep, poly1305_x86_64, ppp_async, ppp_generic, ppp_synctty, pppoe, pppox, psnap, qnx4, qnx6, raid6_pq, raw_gadget, rds, rds_tcp, reiserfs, rfcomm, romfs, rose, sch_cake, sch_cbs, sch_choke, sch_codel, sch_drr, sch_etf, sch_ets, sch_fq, sch_fq_codel, sch_fq_pie, sch_gred, sch_hfsc, sch_hhf, sch_htb, sch_ingress, sch_mqprio, sch_mqprio_lib, sch_multiq, sch_netem, sch_pie, sch_plug, sch_prio, sch_qfq, sch_red, sch_sfb, sch_sfq, sch_skbprio, sch_taprio, sch_tbf, sch_teql, slhc, slip, snd_aloop, snd_dummy, snd_seq_dummy, squashfs, stp, sysv, team, tipc, tun, udf, udp_tunnel, ufs, uhid, uinput, usbhid, usblp, usbserial, vcan, veth, vfat, vgem, vhost, vhost_iotlb, vhost_net, vhost_vsock, virtual_ncidev, vkms, vmw_vsock_virtio_transport_common, vport_geneve, vport_vxlan, vsock, vsock_diag, vsock_loopback, vsockmon, vxcan, vxlan, wacom, wireguard, xfs, xor, xt_LOG, xt_MASQUERADE, xt_TEE, xt_addrtype, xt_dccp, xt_l2tp, xt_mark, xt_nat, xt_u32, xxhash_generic, zstd_compress

### Stack of the crashing task (from the faulting instruction)
  #0 nilfs_btree_assign [nilfs2] at btree.c:2319
  #1 nilfs_bmap_assign [nilfs2] at bmap.c:390
  #2 nilfs_segctor_update_payload_blocknr [nilfs2] at segment.c:1628
  #3 nilfs_segctor_assign [nilfs2] at segment.c:1628
  #4 nilfs_segctor_do_construct [nilfs2] at segment.c:1628
  #5 nilfs_segctor_construct [nilfs2] at segment.c:2455
  #6 nilfs_segctor_thread_construct [nilfs2] at segment.c:2589
  #7 nilfs_segctor_thread [nilfs2] at segment.c:2589
  #8 kthread
  #9 ret_from_fork
  #10 ret_from_fork_asm

### Next
- `run_drgn_command` runs drgn Python against this dump (`prog`, helpers imported), for example `print(prog['g_name'])` or `for t in for_each_task(prog): ...`; `dmesg()` prints the kernel log.
