"use client";
import { Component, type ReactNode } from "react";

type Props = { readonly children: ReactNode; readonly onFail: () => void };
type State = { readonly has_failed: boolean };

/**
 * 地図の部品の中で思わぬ失敗が起きても、**画面ごと止めない**（一覧とポートの画面は残す）。
 * 描く途中の失敗を受け止められるのは、React ではクラスの部品だけ。
 */
export class MapBoundary extends Component<Props, State> {
  override state: State = { has_failed: false };

  static getDerivedStateFromError(): State {
    return { has_failed: true };
  }

  override componentDidCatch(): void {
    this.props.onFail();
  }

  override render(): ReactNode {
    return this.state.has_failed ? null : this.props.children;
  }
}
