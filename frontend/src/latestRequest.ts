// 每次发起请求都使之前的结果失效。旧请求结束时也不能关闭新请求的加载状态。
export function latestRequest() {
  let current = 0
  return () => {
    const id = ++current
    return () => current === id
  }
}
