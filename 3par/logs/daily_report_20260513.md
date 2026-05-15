## 🔴 3PAR Daily Report — 2026-05-13

**Report Time:** 2026-05-13 20:00:11
**Data Refreshed:** Spec @ 05-12 10:52 | Analysis @ 05-12 10:52

### 💾 Storage Capacity
- **CPG Usage:** 99.5% (max 13,404 GiB)
- **Disk:** 32,273 / 84,870 GiB used (38.0%), 52,594 GiB free
  - **SSD:** 67.5% used (12,064 / 17,870 GiB)
  - **FC:** 30.2% used (20,209 / 67,000 GiB)
- ⚠️ **CPGs >95%:** SSD_r5, CPG_SAS_R6_6D2P, CPG_SSD_R5_4D1P

### 🔧 Control Nodes
- **Total:** 2 | **Online:** 2 | **Offline:** 0
- **All Normal:** ✅ Yes
- **Cache Full:** ✅ Yes
- ⚠️ **Nodes with alerts:** 7CE848P14U-0, 7CE848P14U-1

### 💿 Physical Drives
- **Total:** 50
- **Normal:** 50 | **Failed:** 0 | **Degraded:** 0
- ⚠️ **Drives with errors:** 0:6:0

### 🔌 Ports
- **Total:** 14 | **Ready:** 12 | **Offline:** 2
- **RCIP Remote Ports (offline, expected):** 0:3:1, 1:3:1

### 🚨 Active Alerts (24h)
- **Total:** 2
- **Critical:** 0 | **Warning:** 1 | **OK:** 1
- **Top alerts:**
  - [OK] Node 0 eth0 Ethernet device error detected, Receive Drop count increased by :(48) (6%). (x119)
  - [Warning] File Services 0(30) Failed (null) (x2)

### 📋 Recommendations
1. 立即扩展高使用率 CPG 容量
2. 更换存在不可纠正错误的磁盘 0:6:0
3. 检查离线端口 0:3:1 和 1:3:1 的物理连接
4. 调查控制节点新增 Critical/Major 告警根因

**Summary:** 系统存储容量接近饱和，关键 CPG 使用率超 95%，需紧急扩容。存在潜在磁盘故障风险及网络端口异常，建议立即干预。

### 🖥️ Hosts
- **Total:** 13 | **All Normal:** ✅