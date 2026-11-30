window.MarksView = {
  props: ["rows", "mtm", "instruments"],
  emits: ["refresh"],
  data() {
    return {
      form: { instrument_id: "", mark: "", index_price: "", source: "manual" },
      err: "", reject: null,
    };
  },
  methods: {
    async save() {
      this.err = ""; this.reject = null;
      try {
        await BasisAPI.upsertMark({
          instrument_id: Number(this.form.instrument_id),
          mark: Number(this.form.mark),
          index_price: Number(this.form.index_price),
          source: this.form.source,
        });
        this.$emit("refresh");
      } catch (e) {
        const d = e.data && e.data.detail;
        if (d && typeof d === "object") {
          this.reject = d;
          this.err = (d.detail || e.message) + " · 拒写码 " + (d.reject_code || "-")
            + " · 正式标记增量 " + (d.official_delta ?? 0);
        } else { this.err = e.message; }
      }
    }
  },
  template: `
  <div>
    <div class="panel">
      <h3>更新标记价</h3>
      <div class="form-grid">
        <div><label>标的</label>
          <select v-model="form.instrument_id"><option value="">选择</option>
            <option v-for="i in instruments" :value="i.id">{{ i.symbol }}</option></select></div>
        <div><label>标记价</label><input v-model="form.mark" /></div>
        <div><label>指数价</label><input v-model="form.index_price" /></div>
        <div><label>来源</label>
          <select v-model="form.source">
            <option value="manual">人工</option>
            <option value="oracle_bridge">链上预言机桥</option>
            <option value="cex_bridge">中心化所行情桥</option>
          </select></div>
      </div>
      <div class="row"><button class="btn" @click="save">写入</button></div>
      <p class="meta" v-if="reject">
        桥接态 {{ reject.bridge_state }} · 拒写码 {{ reject.reject_code }} ·
        空桩期桥接结果禁止写正式标记价，正式标记零增（ORACLE_STUB_UNIMPLEMENTED）
      </p>
      <div class="err" v-if="err">{{ err }}</div>
    </div>
    <div class="panel">
      <h3>标记价</h3>
      <table>
        <thead><tr><th>标的</th><th>标记</th><th>指数</th><th>基差(bps)</th><th>来源</th><th>桥接态</th><th>可入正式</th></tr></thead>
        <tbody>
          <tr v-for="r in rows" :key="r.instrument_id">
            <td>{{ r.symbol || r.instrument_id }}</td><td>{{ r.mark }}</td><td>{{ r.index_price }}</td>
            <td>{{ r.basis_bps }}</td><td>{{ r.source }}</td><td>{{ r.bridge_state }}</td>
            <td>{{ r.official_usable ? "是" : "否（空桩拒写）" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel">
      <h3>盯市未实现</h3>
      <p class="meta">空桩期盯市只吃人工来源标记，桥接假价回退为均价。</p>
      <table>
        <thead><tr><th>簿</th><th>标的</th><th>仓位</th><th>均价</th><th>标记</th><th>标记来源</th><th>桥接态</th><th>UPNL</th></tr></thead>
        <tbody>
          <tr v-for="(r,i) in mtm" :key="i">
            <td>{{ r.sleeve_id }}</td><td>{{ r.instrument_id }}</td><td>{{ r.qty }}</td>
            <td>{{ r.avg_entry }}</td><td>{{ r.mark }}</td><td>{{ r.mark_source }}</td>
            <td>{{ r.bridge_state }}</td><td>{{ r.upnl }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`
};
