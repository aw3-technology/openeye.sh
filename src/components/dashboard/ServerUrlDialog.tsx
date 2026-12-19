import { useState } from "react";
import { useOpenEyeConnection } from "@/hooks/useOpenEyeConnection";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Settings } from "lucide-react";
import { getStoredServerKey, setStoredServerKey } from "@/lib/openeye-client";

export function ServerUrlDialog() {
  const { serverUrl, setServerUrl, isCloudDeployment } = useOpenEyeConnection();
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState(serverUrl);
  const [apiKey, setApiKey] = useState(getStoredServerKey);
  const placeholder = "http://localhost:8000";

  const isValidUrl = (s: string) => {
    try {
      const u = new URL(s);
      return u.protocol === "http:" || u.protocol === "https:";
    } catch {
      return false;
    }
  };

  const handleSave = () => {
    const trimmed = url.replace(/\/+$/, "");
    if (!isValidUrl(trimmed)) {
      return;
    }
    setStoredServerKey(apiKey.trim());
    setServerUrl(trimmed);
    setOpen(false);
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="gap-2">
          <Settings className="h-3.5 w-3.5" />
          Server
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>OpenEye Server URL</DialogTitle>
          <DialogDescription>
            {isCloudDeployment
              ? "Run `openeye serve` on this computer and use http://localhost:8000, or enter the HTTPS URL of a server you host. If your browser blocks the connection, serve it over HTTPS instead."
              : "Enter the URL of your running `openeye serve` instance."}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="server-url">Server URL</Label>
          <Input
            id="server-url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder={placeholder}
          />
          <Label htmlFor="server-api-key">API key (optional)</Label>
          <Input
            id="server-api-key"
            type="password"
            autoComplete="off"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="Only if you started the server with --api-key"
          />
          <p className="text-xs text-muted-foreground">
            Stored in this browser only and sent only to this server.
          </p>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button onClick={handleSave} disabled={!isValidUrl(url.replace(/\/+$/, ""))}>Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
