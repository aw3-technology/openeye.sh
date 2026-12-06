import { motion } from "framer-motion";

export function DeployAnywhereSection() {
  return (
    <section className="py-[15vh] px-4">
      <div className="container max-w-6xl mx-auto">
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ duration: 0.3, ease: [0.2, 0.8, 0.2, 1] }}
        >
          <div className="font-mono text-xs uppercase tracking-widest text-muted-foreground mb-4">
            Deploy Anywhere
          </div>
          <h2 className="font-display text-4xl md:text-5xl font-light leading-[1.08] tracking-[-0.01em] mb-4">
            Self-hosted computer vision. Your cameras, your data.
          </h2>
          <p className="text-muted-foreground mb-12 max-w-2xl">
            Registry models run locally. Camera feeds stay on your network — deploy on laptops, edge devices, or on-prem servers.
          </p>
        </motion.div>

        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6 mb-16">
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0, duration: 0.2, ease: [0.2, 0.8, 0.2, 1] }}
            className="border border-foreground/[0.06] rounded-outer p-6 bg-foreground/[0.02]"
          >
            <div className="font-mono text-xs uppercase tracking-widest text-terminal-green mb-3">Self-Hosted</div>
            <h3 className="font-display text-base font-light mb-2">Full data sovereignty</h3>
            <p className="text-sm text-muted-foreground leading-relaxed">
              Detection, depth and segmentation run on your machine with no cloud calls — run in air-gapped environments or on-device at the edge.
            </p>
            <div className="font-mono text-xs bg-secondary text-oe-green px-3 py-2 rounded-inner border mt-3 overflow-x-auto">
              openeye serve yolov8 --port 8000
            </div>
          </motion.div>
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.05, duration: 0.2, ease: [0.2, 0.8, 0.2, 1] }}
            className="border border-foreground/[0.06] rounded-outer p-6 bg-foreground/[0.02]"
          >
            <div className="font-mono text-xs uppercase tracking-widest text-terminal-green mb-3">REST + WebSocket</div>
            <h3 className="font-display text-base font-light mb-2">API-first architecture</h3>
            <p className="text-sm text-muted-foreground leading-relaxed">
              FastAPI server with REST endpoints for image inference, WebSocket streams for real-time feeds, and a built-in browser dashboard.
            </p>
            <div className="font-mono text-xs bg-secondary text-oe-green px-3 py-2 rounded-inner border mt-3 overflow-x-auto">
              curl -X POST localhost:8000/predict -F "file=@photo.jpg"
            </div>
          </motion.div>
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ delay: 0.1, duration: 0.2, ease: [0.2, 0.8, 0.2, 1] }}
            className="border border-foreground/[0.06] rounded-outer p-6 bg-foreground/[0.02]"
          >
            <div className="font-mono text-xs uppercase tracking-widest text-terminal-green mb-3">Fleet</div>
            <h3 className="font-display text-base font-light mb-2">Multi-device management</h3>
            <p className="text-sm text-muted-foreground leading-relaxed">
              Register and monitor edge devices from the CLI. Canary deployments, rolling updates, and device configuration built in.
            </p>
            <div className="font-mono text-xs bg-secondary text-oe-green px-3 py-2 rounded-inner border mt-3 overflow-x-auto">
              openeye fleet deploy --model yolov8 --version 2.0 --strategy canary
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  );
}
