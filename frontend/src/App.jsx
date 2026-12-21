import { useEffect, useRef, useState } from "react";

const API_BASE = "http://127.0.0.1:8000";

const SUGGESTION_CHIPS = [
  "Order something spicy under ₹300, no peanuts, I am veg",
  "Kuch tasty South Indian dikhao Bengaluru mein",
  "Show Jain-friendly options under ₹400",
  "Order food for me",
];

export default function App() {
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState({
    city: "Bengaluru",
    diet: "veg",
    allergens: ["peanut"],
    default_budget: 500,
  });
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content:
        "Hey! I'm **Twiggy Genie** 🍽️ Tell me what you're craving (English or Hinglish), and I'll find safe dishes matching your diet & allergies.",
    },
  ]);
  const [traces, setTraces] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [cart, setCart] = useState({ items: [], subtotal: 0, delivery_eta_min: 0, restaurant: null });
  const [activeOrder, setActiveOrder] = useState(null);
  const endRef = useRef(null);

  // Create a fresh authenticated user session on load
  useEffect(() => {
    async function initSession() {
      const res = await fetch(`${API_BASE}/api/eval/token`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          diet: "veg",
          allergens: ["peanut"],
          city: "Bengaluru",
          budget: 500,
        }),
      });
      const data = await res.json();
      setToken(data.token);
      setProfile(data.user);
    }
    initSession();
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, traces]);

  async function refreshCart(authToken = token) {
    if (!authToken) return;
    const res = await fetch(`${API_BASE}/api/cart`, {
      headers: { Authorization: `Bearer ${authToken}` },
    });
    if (res.ok) setCart(await res.json());
  }

  function startOrderStream(orderId, authToken = token) {
    // Poll SSE-compatible fetch stream with Bearer header
    fetch(`${API_BASE}/api/orders/${orderId}/stream`, {
      headers: { Authorization: `Bearer ${authToken}` },
    }).then(async (res) => {
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split("\n\n");
        buf = parts.pop() || "";
        for (const p of parts) {
          if (p.startsWith("data: ")) {
            const payload = JSON.parse(p.slice(6));
            if (!payload.error) setActiveOrder(payload);
          }
        }
      }
    });
  }

  async function sendMessage(text) {
    const trimmed = text.trim();
    if (!trimmed || !token || loading) return;

    const nextMessages = [...messages, { role: "user", content: trimmed }];
    setMessages(nextMessages);
    setInput("");
    setLoading(true);

    try {
      const res = await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          token,
          messages: nextMessages.map((m) => ({ role: m.role, content: m.content })),
        }),
      });

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() || "";

        for (const raw of events) {
          if (!raw.startsWith("data: ")) continue;
          const ev = JSON.parse(raw.slice(6));
          if (ev.type === "tool_call") {
            setTraces((t) => [...t, { id: Date.now() + Math.random(), name: ev.name, args: ev.args, result: null }]);
          } else if (ev.type === "tool_result") {
            setTraces((t) => {
              const copy = [...t];
              for (let i = copy.length - 1; i >= 0; i--) {
                if (copy[i].name === ev.name && copy[i].result === null) {
                  copy[i] = { ...copy[i], result: ev.result };
                  break;
                }
              }
              return copy;
            });
            if (ev.name === "add_to_cart" || ev.name === "view_cart" || ev.name === "preview_order") {
              refreshCart();
            }
            if (ev.name === "place_order" && ev.result?.order_id) {
              setActiveOrder(ev.result);
              refreshCart();
              startOrderStream(ev.result.order_id);
            }
          } else if (ev.type === "text") {
            setMessages((m) => [...m, { role: "assistant", content: ev.content }]);
          } else if (ev.type === "error") {
            setMessages((m) => [...m, { role: "assistant", content: `⚠️ ${ev.content}` }]);
          }
        }
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app">
      <div className="main-col">
        <header className="header">
          <div className="brand">
            <span>Twiggy Genie</span>
            <span className="brand-badge">MCP Agent</span>
          </div>
          <div className="profile-pill">
            {profile.city} • {profile.diet?.toUpperCase()} • No {(profile.allergens || []).join(", ") || "allergens"}
          </div>
        </header>

        <div className="chat-area">
          {messages.map((m, i) => (
            <div key={i} className={`msg ${m.role}`}>
              {m.content}
            </div>
          ))}

          {traces.slice(-6).map((tr) => (
            <details key={tr.id} className="trace-card">
              <summary>
                🔧 MCP Tool: {tr.name} {tr.result ? "✓" : "…"}
              </summary>
              <pre>
                {`args: ${JSON.stringify(tr.args, null, 2)}\n`}
                {tr.result ? `result: ${JSON.stringify(tr.result, null, 2).slice(0, 600)}` : ""}
              </pre>
            </details>
          ))}

          {loading && <div className="msg assistant">Thinking & calling MCP tools…</div>}
          <div ref={endRef} />
        </div>

        <div className="chips">
          {SUGGESTION_CHIPS.map((chip) => (
            <button key={chip} className="chip" onClick={() => sendMessage(chip)}>
              {chip}
            </button>
          ))}
        </div>

        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage(input);
          }}
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask Genie in English or Hinglish… (e.g. spicy veg under ₹300)"
          />
          <button className="btn" type="submit" disabled={loading || !token}>
            Send
          </button>
        </form>
      </div>

      <aside className="sidebar">
        <div className="card">
          <h3>
            <span>Live Cart</span>
            <span>{cart.items?.length || 0} item(s)</span>
          </h3>
          {cart.restaurant && (
            <div style={{ fontSize: 12, color: "#98a2b3", marginBottom: 8 }}>
              {cart.restaurant.name} • ETA ~{cart.delivery_eta_min} min
            </div>
          )}
          {!cart.items?.length ? (
            <div style={{ fontSize: 13, color: "#98a2b3" }}>Your cart is empty.</div>
          ) : (
            <>
              {cart.items.map((item) => (
                <div key={item.dish_id} className="cart-item">
                  <span>
                    {item.quantity}× {item.name}
                  </span>
                  <span>₹{item.line_total}</span>
                </div>
              ))}
              <div className="total-row">
                <span>Total</span>
                <span>₹{cart.subtotal}</span>
              </div>
            </>
          )}
        </div>

        <div className="card">
          <h3>Live Order Tracker</h3>
          {!activeOrder ? (
            <div style={{ fontSize: 13, color: "#98a2b3" }}>No active order yet.</div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 6, fontSize: 13 }}>
              <div>
                <strong>{activeOrder.order_id}</strong>
              </div>
              <div>{activeOrder.restaurant_name}</div>
              <div>
                <span className="status-badge">{activeOrder.status}</span>
              </div>
              <div style={{ color: "#98a2b3" }}>
                Total ₹{activeOrder.total_amount} • ETA ~{activeOrder.delivery_eta_min} min
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}