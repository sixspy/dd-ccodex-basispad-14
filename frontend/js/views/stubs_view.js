window.StubsView = {
  props: ["stubs"],
  data() { return { msg: "", handover: null }; },
  methods: {
    async ping(key) {
      try {
        await BasisAPI.callStub(key);
        this.msg = key + " 意外成功";
      } catch (e) {
        const d = e.data || {};
        this.msg = key + " → " + (e.status || "") + " " + (e.message || "")
          + " · 桥接态 " + (d.bridge_state || "-") + " · 拒写码 " + (d.reject_code || "-");
      }
    },
    async loadHandover() {
      try { this.handover = await BasisAPI.stubHandover(); }
      catch (e) { this.msg = e.message; }
    }
  },
  template: `
  <div class="panel">
    <h3>空桩</h3>
    <p class="meta">链上预言机与 CEX 行情桥固定 501；空桩期桥接结果禁止写正式标记价，正式标记零增。</p>
    <div class="row" style="margin-bottom:12px">
      <button class="btn secondary" v-for="s in stubs" :key="s.key" @click="ping(s.key)">探测 {{ s.title }}</button>
      <button class="btn secondary" @click="loadHandover">交班点名</button>
    </div>
    <div class="err" v-if="msg">{{ msg }}</div>
    <div class="panel" v-if="handover">
      <p class="meta">桥接态 {{ handover.bridge_state }} · 禁写 {{ handover.write_ban }} ·
        互斥点 {{ handover.mutex }} · 口径 {{ handover.path_choice }}</p>
      <p class="meta">拒写码 {{ handover.reject_codes.join(" / ") }} ·
        空桩期正式标记增量 {{ handover.official_mark_delta_on_stub }} ·
        已拒写 {{ handover.rejected_write_count }} 次</p>
    </div>
    <table>
      <thead><tr><th>键</th><th>标题</th><th>路径</th><th>状态</th><th>桥接态</th><th>禁写</th></tr></thead>
      <tbody>
        <tr v-for="s in stubs" :key="s.key">
          <td>{{ s.key }}</td><td>{{ s.title }}</td><td>{{ s.path }}</td><td>{{ s.status }}</td>
          <td>{{ s.bridge_state }}</td><td>{{ s.write_ban ? "是" : "否" }}</td>
        </tr>
      </tbody>
    </table>
  </div>`
};
