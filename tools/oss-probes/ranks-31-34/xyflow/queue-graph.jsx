import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { ReactFlow, useNodesState, getViewportForBounds } from "@xyflow/react";
import "@xyflow/react/dist/style.css";

document.body.style.cssText = "margin:0;font:14px system-ui";
const labels = ["Материалы", "Монтаж", "Проверка"];
const nodes = labels.map((label, index) => ({
  id: ["source", "assembly", "review"][index],
  position: { x: index * 600 + 20, y: 120 },
  data: { label },
  ariaLabel: label,
  width: 130,
  height: 45,
}));
const edges = [
  { id: "source-assembly", source: "source", target: "assembly", ariaLabel: "Материалы к монтажу" },
  { id: "assembly-review", source: "assembly", target: "review", ariaLabel: "Монтаж к проверке" },
];

function Trial() {
  const [editable, setEditable] = useState(false);
  const [graphNodes, , onNodesChange] = useNodesState(nodes);
  const [asked, setAsked] = useState(null);
  return (
    <main>
      <button onClick={() => setEditable(value => !value)}>Изменить расположение</button>
      <output aria-label="Выбранное задание">{asked ?? ""}</output>
      <div style={{ width: "100%", height: 420 }}>
        <ReactFlow
          nodes={graphNodes} edges={edges} nodesDraggable={editable} nodesConnectable={false}
          onNodesChange={onNodesChange} onNodeClick={(_, node) => setAsked(node.id)}
          deleteKeyCode={null} nodesFocusable edgesFocusable
          ariaLabelConfig={{ "node.a11yDescription.default": "Выберите карточку клавишей Enter." }}
        />
      </div>
      <output id="positions">{JSON.stringify(Object.fromEntries(graphNodes.map(node => [node.id, node.position])))}</output>
    </main>
  );
}

window.flowFit = (width, height) =>
  getViewportForBounds({ x: 20, y: 120, width: 1330, height: 45 }, width, height, 0.1, 2, 0.2);
createRoot(document.getElementById("root")).render(<Trial />);
