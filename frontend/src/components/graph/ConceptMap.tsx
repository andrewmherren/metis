import type { ComponentType } from "react";

import ConceptGraph from "../ConceptGraph";
import LayeredMap from "./LayeredMap";
import OutlineMap from "./OutlineMap";
import type { MapViewName, MapViewProps } from "./types";

function WholeWeb(props: MapViewProps) {
  return <ConceptGraph {...props} view="fit" />;
}

function FollowingWeb(props: MapViewProps) {
  return <ConceptGraph {...props} view="focus" />;
}

/**
 * The map views, by name (TECH_SPEC D58, D63): the factory every map is drawn through. The
 * graph styles are a Dev settings choice; the outline is a course's other tab. To add a graph
 * style: a component taking MapViewProps, an entry here, and its name in Dev settings
 * (backend app/accounts/dev_options.py MAP_VIEWS; frontend components/DevSettings.tsx).
 */
const VIEWS: Record<MapViewName, ComponentType<MapViewProps>> = {
  fit: WholeWeb,
  focus: FollowingWeb,
  layers: LayeredMap,
  outline: OutlineMap,
};

export default function ConceptMap({ view, ...props }: MapViewProps & { view: MapViewName }) {
  const View = VIEWS[view] ?? VIEWS.layers;
  return <View {...props} />;
}
