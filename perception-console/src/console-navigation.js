export const doorwaySource = 'doorway-replay';
export const doorwayWorkspace = `/?source=${doorwaySource}&view=surround`;

export const mainDestinations = [
  { path: '/', href: '/?source=pedestrian', label: 'Robot view' },
  { path: '/cameras', label: 'Cameras' },
  { path: '/cameras/scene', label: 'Perception replay' },
];

export const toolDestinations = [
  { path: '/cameras/replay', label: 'Camera simulation' },
  { path: '/cameras/study/recorded', label: 'Recognition test' },
  { path: '/cameras/study', label: 'Layout comparison' },
  { path: '/cameras/transport', label: 'Transport benchmark' },
  { path: '/rgbd', label: 'RGB-D replay' },
  { path: '/survey', label: 'Site survey' },
  { path: '/behavior-replay', label: 'State-aware replay' },
];

const destinations = [...mainDestinations, ...toolDestinations];

export function consoleDestination(pathname) {
  const path = pathname === '/cameras/live' ? '/cameras' : pathname;
  return destinations.find(destination => destination.path === path) ?? mainDestinations[0];
}
