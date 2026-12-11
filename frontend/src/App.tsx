import React, { Suspense, lazy } from "react";
import { Route, Routes } from "react-router-dom";
import Shell from "./components/Shell";
import { Spinner } from "./components/ui";

const pages = {
  Dashboard: lazy(() => import("./features/Dashboard")), Create: lazy(() => import("./features/Create")), Video: lazy(() => import("./features/Video")), ImageStudio: lazy(() => import("./features/ImageStudio")),
  Thumbnail: lazy(() => import("./features/Thumbnail")), Audio: lazy(() => import("./features/Audio")), Repurpose: lazy(() => import("./features/Repurpose")), Planner: lazy(() => import("./features/Planner")),
  Growth: lazy(() => import("./features/Growth")), Automation: lazy(() => import("./features/Automation")), Library: lazy(() => import("./features/Library")), Brand: lazy(() => import("./features/Brand")),
  Models: lazy(() => import("./features/Models")), SettingsPage: lazy(() => import("./features/SettingsPage")), Tools: lazy(() => import("./features/Tools")), Projects: lazy(() => import("./features/Projects")),
};

export default function App() {
  return <Suspense fallback={<div className="flex h-40 items-center justify-center"><Spinner /></div>}><Routes><Route element={<Shell />}>
    <Route index element={<pages.Dashboard />} /><Route path="create" element={<pages.Create />} /><Route path="video" element={<pages.Video />} /><Route path="image" element={<pages.ImageStudio />} />
    <Route path="thumbnail" element={<pages.Thumbnail />} /><Route path="audio" element={<pages.Audio />} /><Route path="repurpose" element={<pages.Repurpose />} /><Route path="planner" element={<pages.Planner />} />
    <Route path="growth" element={<pages.Growth />} /><Route path="automation" element={<pages.Automation />} /><Route path="library" element={<pages.Library />} /><Route path="brand" element={<pages.Brand />} />
    <Route path="models" element={<pages.Models />} /><Route path="settings" element={<pages.SettingsPage />} /><Route path="tools" element={<pages.Tools />} />
    <Route path="projects" element={<pages.Projects />} /><Route path="projects/:id" element={<pages.Projects />} />
  </Route></Routes></Suspense>;
}
