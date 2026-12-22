import { Component } from 'react'
import { ErrorState } from './States'

/** Keeps a crash in one page from blanking the whole app. Keyed by path, so navigating resets it. */
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  render() {
    if (this.state.error) {
      return (
        <ErrorState
          error={{ message: 'This page failed to render. Try reloading it.', code: this.state.error.name }}
          onRetry={() => this.setState({ error: null })}
        />
      )
    }
    return this.props.children
  }
}
