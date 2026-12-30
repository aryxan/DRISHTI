import type { CSSProperties, HTMLAttributes, ReactNode, RefObject } from 'react';

export interface GlassMaterialProps {
  refraction?: number;
  depth?: number;
  zoom?: number;
  dispersion?: number;
  frost?: number;
  saturation?: number;
  brightness?: number;
  shine?: number;
  lightAngle?: number;
  shadow?: number;
  followPointer?: boolean;
  backdrop?: RefObject<HTMLElement | null>;
  showFps?: boolean;
}

export interface GlassSurfaceProps
  extends GlassMaterialProps,
    Omit<HTMLAttributes<HTMLDivElement>, 'children'> {
  children?: ReactNode;
  width?: number | string;
  height?: number | string;
  borderRadius?: number;
  shape?: string;
  tint?: string;
  tintOpacity?: number;
  cutout?: boolean;
  elasticity?: number;
  interactive?: boolean;
  adaptive?: boolean;
  intro?: boolean;
  introDelay?: number;
  className?: string;
  style?: CSSProperties;
}

export interface GlassGroupProps
  extends GlassMaterialProps,
    Omit<HTMLAttributes<HTMLDivElement>, 'children'> {
  children?: ReactNode;
  merge?: number;
  className?: string;
  style?: CSSProperties;
}

export const GlassGroup: React.ForwardRefExoticComponent<
  GlassGroupProps & React.RefAttributes<HTMLDivElement | null>
>;

declare const GlassSurface: React.ForwardRefExoticComponent<
  GlassSurfaceProps & React.RefAttributes<HTMLDivElement | null>
>;

export default GlassSurface;
