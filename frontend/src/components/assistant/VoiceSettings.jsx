import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { Button } from "../ui/Button";

const LISTEN = [
  ["free", "Free · on this computer (best free Urdu)"],
  ["good", "Paid · good"],
  ["best", "Paid · best"],
];
const SPEAK = [
  ["good", "Paid · good"],
  ["best", "Paid · best"],
  ["off", "Off · text only"],
];

/** Each person chooses how the assistant listens to them and speaks to them. */
export function VoiceSettings({ onChange }) {
  const { user } = useAuth();
  const toast = useToast();
  const [data, setData] = useState(null);

  const load = () => endpoints.aiVoice().then(setData).catch((err) => toast.error(err.message));
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const downloading = data?.free.downloading;
  useEffect(() => {
    if (downloading == null) return undefined;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [downloading == null]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!data) return null;
  const choose = async (key, value) => {
    try {
      setData(await endpoints.aiSetVoice({ listen: data.listen, speak: data.speak, [key]: value }));
      onChange?.();
    } catch (err) {
      toast.error(err.message);
    }
  };
  const download = async () => {
    try {
      setData(await endpoints.aiInstallVoice());
    } catch (err) {
      toast.error(err.message);
    }
  };
  const { free } = data;

  return (
    <div className="card voice-settings">
      <label>
        Written replies
        <select value={data.reply} onChange={(event) => choose("reply", event.target.value)}>
          <option value="roman_ur">Roman Urdu</option>
          <option value="en">English</option>
        </select>
      </label>
      <label>
        Listening
        <select value={data.listen} onChange={(event) => choose("listen", event.target.value)}>
          {LISTEN.map(([value, label]) => (
            <option key={value} value={value} disabled={value === "free" && !free.possible}>{label}</option>
          ))}
        </select>
      </label>
      <label>
        Speaking (Urdu)
        <select value={data.speak} onChange={(event) => choose("speak", event.target.value)}>
          {SPEAK.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      {!free.possible && <p className="muted">Free listening needs {free.needs_gb} GB of memory or more.</p>}
      {data.listen === "free" && !free.installed && (
        free.downloading != null ? (
          <p role="status">Downloading… {free.downloading}%</p>
        ) : user?.role === "cashier" ? (
          <p className="muted">Ask the owner or a manager to download free listening.</p>
        ) : (
          <p>
            <Button size="sm" onClick={download}>Download</Button>{" "}
            <span className="muted">{free.size_mb} MB, once. It then works without internet.</span>
          </p>
        )
      )}
      {data.listen === "free" && free.installed && <p className="muted">Free listening is ready.</p>}
      {free.error && <p className="muted" role="alert">{free.error}</p>}
      <p className="muted">
        Paid voices use the business&apos;s assistant bill. Free speaking is not available yet. If the account does
        not allow the best voice, the good one is used.
      </p>
    </div>
  );
}
