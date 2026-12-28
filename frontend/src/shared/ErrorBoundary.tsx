import { Component, type ReactNode } from 'react'
import { t } from '../i18n'

type State = { error: Error | null }

/** 화면 일부가 오류로 멈춰도 빈 화면 대신 이유와 돌아갈 길을 보여 준다. */
export class ErrorBoundary extends Component<{ children: ReactNode; onBack: () => void; /** 돌아가는 단추의 글(없으면 '서재로') */ back?: string }, State> {
  state: State = { error: null }
  static getDerivedStateFromError(error: Error) {
    return { error }
  }
  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="page-error">
        <p>{t('eb.msg')(this.state.error.message)}</p>
        <p className="muted small">{t('eb.hint')}</p>
        <div className="row gap" style={{ justifyContent: 'center' }}>
          <button className="btn" onClick={() => location.reload()}>
            {t('eb.reload')}
          </button>
          <button
            className="btn"
            onClick={() => {
              this.setState({ error: null })
              this.props.onBack()
            }}
          >
            {this.props.back ?? t('eb.back')}
          </button>
        </div>
      </div>
    )
  }
}
